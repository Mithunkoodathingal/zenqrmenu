from decimal import Decimal, ROUND_HALF_UP
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import (CentralProviderAccount, CentralWalletTransaction, DeliveryRateCard, DeliveryPricingRule,
    DeliveryWallet, DeliveryWalletTransaction, DeliveryCreditApplication, DeliveryQuote, DeliveryJob, DeliveryRecharge,
    DeliveryAuditLog, DeliverySettlement, DeliveryCollection, DeliveryReconciliation)

PAISE = Decimal("100")
def rupees_to_paise(value):
    try:
        d = Decimal(str(value))
        if not d.is_finite() or d < 0: raise ValueError
        return int((d * PAISE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except Exception:
        raise ValidationError({"amount": ["Enter a valid non-negative amount."]})
def paise_to_rupees(value): return float(Decimal(int(value or 0)) / PAISE)
def wallet_for(restaurant, lock=False):
    qs = DeliveryWallet.objects.select_for_update() if lock else DeliveryWallet.objects
    wallet, _ = qs.get_or_create(restaurant=restaurant)
    return wallet

def audit(action, detail, actor=None, restaurant=None, order=None, metadata=None):
    DeliveryAuditLog.objects.create(actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action, detail=str(detail)[:500], restaurant=restaurant, order=order, metadata=metadata or {})

def wallet_tx(wallet, kind, amount, key, note="", order=None, actor=None):
    row, created = DeliveryWalletTransaction.objects.get_or_create(idempotency_key=key, defaults={
        "wallet": wallet, "kind": kind, "amount_paise": int(amount), "available_after_paise": wallet.available_paise,
        "reserved_after_paise": wallet.reserved_paise, "outstanding_after_paise": wallet.outstanding_paise,
        "credit_used_after_paise": wallet.credit_used_paise, "note": note[:255], "order": order,
        "created_by": actor if getattr(actor, "is_authenticated", False) else None})
    return row

def central_account(): return CentralProviderAccount.current()
def central_credit(amount, reference, actor):
    if amount <= 0: raise ValidationError({"amount": ["Amount must be above zero."]})
    with transaction.atomic():
        account = CentralProviderAccount.objects.select_for_update().get(pk=central_account().pk)
        key = f"central-credit:{reference.strip()}" if reference.strip() else f"central-credit:{uuid.uuid4()}"
        existing = CentralWalletTransaction.objects.filter(idempotency_key=key).first()
        if existing: return account
        account.central_balance_paise += amount; account.save(update_fields=["central_balance_paise", "updated_at"])
        CentralWalletTransaction.objects.create(account=account, kind="top_up", amount_paise=amount,
            balance_after_paise=account.central_balance_paise, reference=reference[:120], note="Admin central wallet top-up", idempotency_key=key,
            created_by=actor)
        audit("central_wallet_topup", f"Central Porter wallet topped up by ₹{paise_to_rupees(amount):.2f}", actor, metadata={"amount_paise": amount})
        return account

def resolve_pricing(restaurant):
    rules = DeliveryPricingRule.objects.filter(active=True).filter(Q(scope="global") | Q(scope="city", city__iexact=restaurant.city) | Q(scope="restaurant", restaurant=restaurant))
    priority = {"global": 0, "city": 1, "restaurant": 2}
    return sorted(rules, key=lambda r: priority[r.scope])[-1] if rules.exists() else None

def fee_for(rule, fare):
    if not rule: return 1500
    percent = (fare * rule.percentage_bps + 5000) // 10000
    if rule.fee_type == "percentage": fee = percent
    elif rule.fee_type == "hybrid": fee = percent + rule.fixed_fee_paise
    else: fee = rule.fixed_fee_paise
    fee = max(fee, rule.minimum_fee_paise)
    if rule.maximum_fee_paise is not None: fee = min(fee, rule.maximum_fee_paise)
    return fee

def estimate_fare(card, distance_km):
    km = max(Decimal("0"), Decimal(str(distance_km)))
    first = max(Decimal("0"), min(km, card.slab_from_km) - card.included_km)
    second = max(Decimal("0"), km - max(card.slab_from_km, card.included_km))
    fare = card.base_fare_paise + int((first * card.additional_per_km_paise).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) + int((second * card.slab_per_km_paise).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) + card.surcharge_paise
    fare += (fare * card.surcharge_pct + 50) // 100
    return max(card.minimum_fare_paise, fare)

def wallet_funding_check(wallet, fare):
    if wallet.status != DeliveryWallet.Status.ACTIVE: return False, "Restaurant delivery wallet is suspended."
    credit = wallet.credit_remaining_paise
    if wallet.available_paise + credit < fare: return False, "Restaurant delivery wallet has insufficient funds or approved credit."
    return True, ""

def funding_check(wallet, fare):
    ok, reason = wallet_funding_check(wallet, fare)
    if not ok: return ok, reason
    central = central_account()
    if central.central_balance_paise < fare: return False, "OrbitDine's central Porter wallet has insufficient funds."
    if not central.enabled or not getattr(settings, "PORTER_API_BASE_URL", "") or not getattr(settings, "PORTER_API_KEY", ""):
        return False, "Porter booking is not enabled; use restaurant-managed manual delivery."
    # The provider adapter remains deliberately disabled until Porter supplies the official API contract.
    return False, "Porter booking adapter is awaiting the verified Enterprise API contract; use manual delivery."

def create_quote(restaurant, distance_km, food_total_paise, destination_latitude=None, destination_longitude=None):
    if not restaurant.enable_delivery: raise ValidationError({"detail": "This restaurant is not accepting delivery orders."})
    km = Decimal(str(distance_km))
    if km <= 0 or km > Decimal(str(restaurant.max_delivery_km)):
        raise ValidationError({"detail": "This address is outside the restaurant's delivery area."})
    card = DeliveryRateCard.objects.filter(active=True, city__iexact=restaurant.city).first()
    if not card: raise ValidationError({"detail": f"No approved delivery rate card is configured for {restaurant.city or 'this city'}. Please choose pickup."})
    fare = estimate_fare(card, km)
    rule = resolve_pricing(restaurant)
    fee = fee_for(rule, fare)
    promo = bool(rule and rule.free_delivery_min_food_paise and food_total_paise >= rule.free_delivery_min_food_paise)
    if promo: fee = 0
    charge = 0 if promo else fare + fee
    wallet = wallet_for(restaurant)
    ok, reason = wallet_funding_check(wallet, fare)
    central = central_account()
    porter_available = bool(central.enabled and central.central_balance_paise >= fare and getattr(settings, "PORTER_API_BASE_URL", "") and getattr(settings, "PORTER_API_KEY", ""))
    if ok and not porter_available: reason = "Porter booking is not currently available; the restaurant will arrange delivery manually at the displayed estimated charge."
    quote = DeliveryQuote.objects.create(restaurant=restaurant, city=restaurant.city or card.city, vehicle=card.vehicle,
        distance_km=km, destination_latitude=Decimal(str(destination_latitude)) if destination_latitude is not None else None,
        destination_longitude=Decimal(str(destination_longitude)) if destination_longitude is not None else None, food_total_paise=food_total_paise, porter_fare_paise=fare, fee_paise=fee,
        customer_charge_paise=charge, kind=DeliveryQuote.Kind.ESTIMATED, deliverable=ok,
        reason="" if ok else reason, expires_at=timezone.now()+timedelta(minutes=10))
    return quote

def quote_out(q):
    return {"id": q.id, "restaurant_id": q.restaurant_id, "city": q.city, "vehicle": q.vehicle,
        "distance_km": float(q.distance_km), "porter_fare": q.porter_fare_paise, "fee": q.fee_paise,
        "customer_charge": q.customer_charge_paise, "promo": q.customer_charge_paise == 0, "kind": q.kind, "deliverable": q.deliverable,
        "porter_available": False, **({"reason": q.reason} if q.reason else {}), "order_id": q.order_id, "at": q.created_at.isoformat(), "expires_at": q.expires_at.isoformat()}

def apply_quote_to_bill(restaurant, quote_id, bill):
    try: q = DeliveryQuote.objects.get(pk=int(quote_id), restaurant=restaurant, order__isnull=True)
    except (DeliveryQuote.DoesNotExist, TypeError, ValueError): raise ValidationError({"logistics_quote_id": ["Delivery quote not found or already used."]})
    if q.expires_at <= timezone.now(): raise ValidationError({"logistics_quote_id": ["Delivery quote expired. Refresh the delivery quote."]})
    if not q.deliverable: raise ValidationError({"detail": q.reason or "Delivery is unavailable for this order."})
    if q.destination_latitude is not None and q.destination_longitude is not None:
        lat = Decimal(str(bill.get("delivery_latitude")))
        lng = Decimal(str(bill.get("delivery_longitude")))
        if abs(lat - q.destination_latitude) > Decimal("0.0001") or abs(lng - q.destination_longitude) > Decimal("0.0001"):
            raise ValidationError({"logistics_quote_id": ["The delivery address changed after the estimate. Refresh the quote."]})
    expected_food_paise = int((Decimal(str(bill["subtotal"])) * PAISE).quantize(Decimal("1")))
    if expected_food_paise != q.food_total_paise:
        raise ValidationError({"logistics_quote_id": ["Your basket changed after the delivery estimate. Refresh the quote."]})
    bill["delivery_charge"] = Decimal(q.customer_charge_paise) / PAISE
    bill["total"] = (bill["subtotal"] - bill["discount_amount"] - bill["online_discount"] + bill["tax_amount"] + bill["delivery_charge"] + bill["tip_amount"]).quantize(Decimal("0.01"))
    return q

def attach_order(order, quote):
    if not quote or quote.restaurant_id != order.restaurant_id: return None
    if quote.order_id and quote.order_id != order.id: raise ValidationError({"logistics_quote_id": ["Quote has already been used."]})
    quote.order = order; quote.save(update_fields=["order"])
    job = DeliveryJob.objects.create(order=order, quote=quote, stage="order_confirmed", quote_kind=quote.kind,
        porter_quote_paise=quote.porter_fare_paise, fee_paise=quote.fee_paise, customer_charge_paise=quote.customer_charge_paise,
        payment_status="payment_pending" if order.payment_method == "online" else "not_started",
        history=[{"stage": "quote_obtained", "at": quote.created_at.isoformat()}, {"stage": "order_confirmed", "at": timezone.now().isoformat()}])
    food = max(0, int((order.subtotal - order.discount_amount - order.online_discount + order.tax_amount) * 100))
    DeliverySettlement.objects.create(order=order, restaurant=order.restaurant, food_proceeds_paise=food,
        customer_delivery_collection_paise=quote.customer_charge_paise, porter_cost_paise=quote.porter_fare_paise,
        orbitdine_fee_paise=quote.fee_paise, transfer_status="pending" if order.payment_method == "online" else "not_started")
    DeliveryCollection.objects.create(order=order, method=order.payment_method, expected_paise=quote.customer_charge_paise,
        due_to_orbitdine_paise=quote.customer_charge_paise if order.payment_method == "cash" else 0)
    DeliveryReconciliation.objects.create(order=order, quoted_porter_cost_paise=quote.porter_fare_paise,
        customer_approved_charge_paise=quote.customer_charge_paise, orbitdine_fee_paise=quote.fee_paise)
    return job

def release_reservation(job, wallet, note, actor=None):
    total = job.reservation_wallet_paise + job.reservation_credit_paise
    if not total: return
    wallet.reserved_paise = max(0, wallet.reserved_paise - total)
    wallet.available_paise += job.reservation_wallet_paise
    wallet.credit_used_paise = max(0, wallet.credit_used_paise - job.reservation_credit_paise)
    wallet.save()
    wallet_tx(wallet, "reservation_release", total, f"log-release:{job.order_id}:{uuid.uuid4()}", note, job.order, actor)
    job.reservation_wallet_paise = 0; job.reservation_credit_paise = 0

def append_stage(job, stage, note=""):
    job.stage = stage
    job.history = list(job.history or []) + [{"stage": stage, "at": timezone.now().isoformat(), **({"note": note} if note else {})}]
    job.save()

def mark_ready(order, actor=None):
    with transaction.atomic():
        job = DeliveryJob.objects.select_for_update().select_related("quote", "order__restaurant").filter(order=order).first()
        if not job: return None
        if job.provider_booking_id or job.stage in ("driver_assigned", "picked_up", "in_transit", "delivered", "manual_delivery"): return job
        wallet = DeliveryWallet.objects.select_for_update().get(restaurant=order.restaurant)
        central = CentralProviderAccount.objects.select_for_update().get(pk=central_account().pk)
        # Revalidate the quote at READY. This implementation uses the approved rate card because Porter live quote API is not verified/configured.
        card = DeliveryRateCard.objects.filter(active=True, city__iexact=order.restaurant.city).first()
        if not card:
            job.failure_reason = "No active Porter rate card is configured."; append_stage(job, "booking_failed", job.failure_reason); return job
        fare = estimate_fare(card, job.quote.distance_km)
        if not central.enabled or not getattr(settings, "PORTER_API_BASE_URL", "") or not getattr(settings, "PORTER_API_KEY", ""):
            job.failure_reason = "Porter Enterprise API credentials and the approved API contract are not configured. Assign your own rider or contact OrbitDine support."
            append_stage(job, "booking_failed", job.failure_reason)
            audit("porter_booking_unavailable", job.failure_reason, actor, order.restaurant, order)
            return job
        if central.central_balance_paise < fare:
            job.failure_reason = "OrbitDine's recorded central Porter balance is insufficient. Use manual delivery or contact platform support."
            append_stage(job, "funding_failed", job.failure_reason)
            audit("porter_central_funds_insufficient", job.failure_reason, actor, order.restaurant, order)
            return job
        ok, reason = funding_check(wallet, fare)
        if not ok:
            job.failure_reason = reason; append_stage(job, "funding_failed", reason); return job
        from_wallet = min(wallet.available_paise, fare); from_credit = fare - from_wallet
        wallet.available_paise -= from_wallet; wallet.reserved_paise += fare; wallet.credit_used_paise += from_credit
        wallet.save()
        job.reservation_wallet_paise, job.reservation_credit_paise = from_wallet, from_credit
        wallet_tx(wallet, "reservation", -fare, f"log-reserve:{order.id}:{uuid.uuid4()}", f"Reserved for {order.order_number}", order, actor)
        if from_credit: wallet_tx(wallet, "credit_utilization", from_credit, f"log-credit:{order.id}:{uuid.uuid4()}", f"Credit reserved for {order.order_number}", order, actor)
        append_stage(job, "ready")
        append_stage(job, "booking_requested")
        # No endpoint paths or request payloads are guessed. Until Porter supplies its signed API contract, fail closed and release the reserve.
        # Deliberately do not call undocumented endpoints. A provider adapter must be enabled after Porter issues API documentation.
        release_reservation(job, wallet, "Released: Porter adapter awaiting verified API contract", actor)
        job.failure_reason = "Porter adapter is awaiting the verified Enterprise API contract. Use manual delivery."
        append_stage(job, "booking_failed", job.failure_reason)
        return job

def mark_manual(order, actor=None):
    with transaction.atomic():
        job = DeliveryJob.objects.select_for_update().filter(order=order).first()
        if not job: raise ValidationError({"detail": "No OrbitDine logistics job exists for this order."})
        wallet = DeliveryWallet.objects.select_for_update().get(restaurant=order.restaurant)
        release_reservation(job, wallet, "Released: restaurant selected own rider", actor)
        job.manual = True; job.failure_reason = ""
        append_stage(job, "manual_delivery", "Delivered by the restaurant's own rider")
        audit("manual_fallback", f"{order.order_number} assigned to restaurant rider", actor, order.restaurant, order)
        return job

def manual_delivery(order, actor=None):
    with transaction.atomic():
        job = DeliveryJob.objects.select_for_update().filter(order=order).first()
        if not job: raise ValidationError({"detail": "No OrbitDine logistics job exists for this order."})
        if job.stage in ("delivered", "customer_cancelled", "porter_cancelled"):
            raise ValidationError({"detail": "This delivery job can no longer be switched to manual delivery."})
        wallet = DeliveryWallet.objects.select_for_update().get(restaurant=order.restaurant)
        release_reservation(job, wallet, "Released for restaurant-managed manual delivery", actor)
        job.manual = True; job.failure_reason = ""
        append_stage(job, "manual_delivery", "Restaurant will complete delivery using its own rider.")
        audit("manual_delivery", f"{order.order_number} switched to restaurant-managed delivery", actor, order.restaurant, order)
        return job


def cancel_job(order, by="customer", actor=None):
    with transaction.atomic():
        job = DeliveryJob.objects.select_for_update().filter(order=order).first()
        if not job: return None
        wallet = DeliveryWallet.objects.select_for_update().get(restaurant=order.restaurant)
        release_reservation(job, wallet, f"Released: cancelled by {by}", actor)
        if job.advance_paise:
            wallet.outstanding_paise = max(0, wallet.outstanding_paise - job.advance_paise)
            wallet.available_paise += job.advance_paise
            wallet.save()
            wallet_tx(wallet, "refund_adjustment", job.advance_paise, f"log-cancel-refund:{order.id}", "Porter advance returned on cancellation", order, actor)
            job.advance_paise = 0
        append_stage(job, "customer_cancelled" if by == "customer" else "porter_cancelled")
        audit("delivery_cancelled", f"{order.order_number} cancelled by {by}", actor, order.restaurant, order)
        return job

def wallet_view(restaurant):
    w = wallet_for(restaurant)
    tx = w.transactions.select_related("order")[:100]
    jobs = DeliveryJob.objects.filter(order__restaurant=restaurant).select_related("order", "quote")[:100]
    apps = DeliveryCreditApplication.objects.filter(restaurant=restaurant).order_by("-created_at")[:30]
    return {"wallet": wallet_out(w), "tx": [tx_out(t) for t in tx], "jobs": [job_out(j) for j in jobs], "credit_apps": [credit_out(a) for a in apps]}

def wallet_out(w):
    return {"restaurant_id": w.restaurant_id, "name": w.restaurant.name, "city": w.restaurant.city,
        "branches": list(w.restaurant.branches.values_list("name", flat=True)),
        "available": w.available_paise, "reserved": w.reserved_paise, "outstanding": w.outstanding_paise,
        "credit_limit": w.credit_limit_paise, "credit_used": w.credit_used_paise, "credit_remaining": w.credit_remaining_paise,
        "credit_expiry": w.credit_expiry.isoformat() if w.credit_expiry else None,
        "credit_status": "expired" if w.credit_status == "active" and w.credit_expiry and w.credit_expiry < timezone.localdate() else w.credit_status,
        "status": w.status, "low_threshold": w.low_balance_threshold_paise}

def tx_out(t):
    return {"id": t.id, "restaurant_id": t.wallet.restaurant_id, "type": t.kind, "amount": t.amount_paise,
        "available_after": t.available_after_paise, "reserved_after": t.reserved_after_paise,
        "outstanding_after": t.outstanding_after_paise, "credit_used_after": t.credit_used_after_paise,
        "note": t.note, "at": t.created_at.isoformat(), "order_id": t.order_id, "key": t.idempotency_key}

def credit_out(a):
    return {"id": a.id, "restaurant_id": a.restaurant_id, "amount": a.amount_paise, "reason": a.reason,
        "status": a.status, "limit": a.approved_limit_paise, "expiry": a.expiry.isoformat() if a.expiry else None,
        "note": a.decision_note, "decided_note": a.decision_note, "approved_limit": a.approved_limit_paise,
        "at": a.created_at.isoformat()}

def job_out(j):
    return {"order_id": j.order_id, "order_number": j.order.order_number, "restaurant_id": j.order.restaurant_id,
        "customer_name": j.order.customer_name, "city": j.quote.city, "quote_id": j.quote_id,
        "food_total": int(j.order.subtotal * 100), "payment_method": j.order.payment_method,
        "at": j.created_at.isoformat(), "stage": j.stage, "history": j.history, "quote_kind": j.quote_kind,
        "porter_quote": j.porter_quote_paise, "fee": j.fee_paise, "customer_charge": j.customer_charge_paise,
        "advance": j.advance_paise, "actual_fare": j.actual_fare_paise, "variance": j.variance_paise,
        "manual": j.manual, "failure": j.failure_reason,
        "reservation": ({"wallet": j.reservation_wallet_paise, "credit": j.reservation_credit_paise} if j.reservation_wallet_paise or j.reservation_credit_paise else None),
        "booking": ({"id": j.provider_booking_id, "driver": j.driver_name, "phone": j.driver_phone, "vehicle": j.vehicle,
                     "plate": j.vehicle_number, "quoted_fare": j.porter_quote_paise, "actual_fare": j.actual_fare_paise,
                     "cancel_charge": 0, "eta_min": j.eta_minutes or 0, "progress": 0, "status": j.provider_status or "assigned"} if j.provider_booking_id else None),
        "fin": {"payment": {"paid":"payment_captured", "captured":"payment_captured", "failed":"failed", "refunded":"refunded"}.get(j.payment_status, "not_started"),
                "transfer": {"pending":"transfer_pending", "created":"transfer_created", "settled":"settlement_completed"}.get(j.transfer_status, j.transfer_status if j.transfer_status in ["failed", "disputed", "not_started", "settlement_completed", "transfer_pending", "transfer_created"] else "not_started"),
                "reimbursement": {"pending":"reimbursement_pending"}.get(j.reimbursement_status, j.reimbursement_status if j.reimbursement_status in ["failed", "disputed", "not_started", "reconciled", "reimbursement_pending"] else "not_started"),
                "reimbursed": j.reimbursed_paise, "variance": j.variance_paise, "revenue": (j.fee_paise if j.stage == "delivered" else None), "refunded": 0},
        "cod": ({"collected_by": j.cod_collected_by, "expected": j.cod_expected_paise, "collected": j.cod_collected_paise,
                 "due_to_orbitdine": j.cod_due_paise, "settled": j.cod_settled_paise,
                 "status": "settlement_completed" if j.cod_status == "settled" else "reimbursement_pending" if j.cod_status in ["collected_due_to_orbitdine", "partially_settled"] else "disputed" if j.cod_status == "disputed" else "not_started"} if j.cod_expected_paise else None)}

def public_tracking(order):
    j = DeliveryJob.objects.filter(order=order).first()
    if not j: return None
    return {"order_id": order.id, "stage": j.stage, "history": j.history, "manual": j.manual,
        "quote_kind": j.quote_kind, "delivery_charge": j.customer_charge_paise,
        "driver": ({"name": j.driver_name, "vehicle": j.vehicle, "eta_min": j.eta_minutes, "progress": 0} if j.provider_booking_id else None)}

def apply_credit(restaurant, amount, reason):
    if amount <= 0: raise ValidationError({"amount": ["Enter an amount above zero."]})
    if not reason.strip(): raise ValidationError({"reason": ["Explain why you need a credit facility."]})
    return DeliveryCreditApplication.objects.create(restaurant=restaurant, amount_paise=amount, reason=reason[:1000])

def recharge_order(restaurant, amount, key):
    if amount < 10000: raise ValidationError({"amount": ["Minimum wallet recharge is ₹100."]})
    existing = DeliveryRecharge.objects.filter(idempotency_key=key).first()
    if existing: return existing
    if not (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET): raise ValidationError({"detail": "Wallet recharge payments are not configured."})
    from payments import gateway
    wallet = wallet_for(restaurant)
    try:
        rz = gateway.create_order(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET, amount, f"delivery-wallet-{restaurant.id}-{key[:20]}", {"restaurant_id": str(restaurant.id), "purpose": "delivery_wallet"})
    except gateway.GatewayError as e:
        raise ValidationError({"detail": str(e)})
    return DeliveryRecharge.objects.create(wallet=wallet, amount_paise=amount, idempotency_key=key, razorpay_order_id=rz["id"])

def verify_recharge(restaurant, data):
    from payments import gateway
    with transaction.atomic():
        recharge = DeliveryRecharge.objects.select_for_update().filter(wallet__restaurant=restaurant, razorpay_order_id=str(data.get("razorpay_order_id") or "")).first()
        if not recharge: raise ValidationError({"detail": "Recharge order not found."})
        if recharge.status == "paid": return recharge
        if not gateway.signature_ok(settings.RAZORPAY_KEY_SECRET, recharge.razorpay_order_id, str(data.get("razorpay_payment_id") or ""), data.get("razorpay_signature")):
            recharge.status = "failed"; recharge.save(update_fields=["status"])
            raise ValidationError({"detail": "Wallet payment signature could not be verified."})
        w = DeliveryWallet.objects.select_for_update().get(pk=recharge.wallet_id)
        credit_repaid = min(w.credit_used_paise, recharge.amount_paise)
        w.credit_used_paise -= credit_repaid
        w.available_paise += recharge.amount_paise - credit_repaid
        w.save()
        wallet_tx(w, "recharge", recharge.amount_paise, f"wallet-recharge:{recharge.id}", "Verified Razorpay wallet recharge")
        if credit_repaid:
            wallet_tx(w, "credit_repayment", -credit_repaid, f"wallet-credit-repay:{recharge.id}", "Recharge allocated to repay used credit")
        recharge.status = "paid"; recharge.razorpay_payment_id = str(data["razorpay_payment_id"]); recharge.paid_at = timezone.now(); recharge.save()
        audit("wallet_recharge", f"Restaurant wallet recharged ₹{paise_to_rupees(recharge.amount_paise):.2f}", restaurant=restaurant, metadata={"recharge_id": recharge.id})
        return recharge

def admin_adjust(wallet, amount, reason, actor):
    if not reason.strip(): raise ValidationError({"reason": ["An adjustment reason is required."]})
    with transaction.atomic():
        w = DeliveryWallet.objects.select_for_update().get(pk=wallet.pk)
        if amount < 0 and w.available_paise < abs(amount): raise ValidationError({"amount": ["Adjustment exceeds available balance."]})
        w.available_paise += amount; w.save()
        wallet_tx(w, "admin_adjustment", amount, f"admin-adjust:{uuid.uuid4()}", reason, actor=actor)
        audit("wallet_adjustment", reason, actor, w.restaurant, metadata={"amount_paise": amount})
        return w

def decide_credit(app, decision, limit, expiry, note, actor):
    with transaction.atomic():
        a = DeliveryCreditApplication.objects.select_for_update().select_related("restaurant").get(pk=app.pk)
        if a.status != "pending": raise ValidationError({"detail": "This application has already been decided."})
        a.status = decision; a.approved_limit_paise = limit if decision == "approved" else None; a.expiry = expiry if decision == "approved" else None
        a.decision_note = note[:500]; a.decided_by = actor; a.decided_at = timezone.now(); a.save()
        if decision == "approved":
            w = wallet_for(a.restaurant, lock=True); w.credit_limit_paise = limit; w.credit_expiry = expiry; w.credit_status = "active"; w.save()
        audit("credit_application_decided", f"Credit application {a.id} {decision}", actor, a.restaurant, metadata={"limit_paise": limit})
        return a

def mark_collection_paid(order, payment=None, collector=""):
    collection = DeliveryCollection.objects.filter(order=order).first()
    if not collection: return
    if collection.method == "online":
        collection.collected_paise = collection.expected_paise
        collection.status = "captured_pending_split"
        collection.reference = getattr(payment, "razorpay_payment_id", "") or ""
        DeliverySettlement.objects.filter(order=order).update(transfer_status="pending")
    else:
        # Cash is collected by the restaurant/driver; the delivery portion remains payable to OrbitDine.
        collection.collected_paise = collection.expected_paise
        collection.due_to_orbitdine_paise = collection.expected_paise
        collection.collected_by = collector or "restaurant_or_driver"
        collection.status = "collected_due_to_orbitdine"
    collection.save()
    job = DeliveryJob.objects.filter(order=order).first()
    if job and collection.method == "cash":
        job.cod_expected_paise = collection.expected_paise
        job.cod_collected_paise = collection.collected_paise
        job.cod_due_paise = collection.due_to_orbitdine_paise
        job.cod_collected_by = collection.collected_by
        job.cod_status = collection.status
        job.save()

def reimburse_advance(order, actor=None):
    job = DeliveryJob.objects.select_for_update().filter(order=order).first()
    if not job or not job.advance_paise: return 0
    collection = DeliveryCollection.objects.select_for_update().filter(order=order).first()
    if not collection: return 0
    if collection.method == "cash" and collection.settled_paise < collection.due_to_orbitdine_paise: return 0
    if collection.method == "online" and collection.status != "settled": return 0
    wallet = DeliveryWallet.objects.select_for_update().get(restaurant=order.restaurant)
    amount = job.advance_paise
    wallet.outstanding_paise = max(0, wallet.outstanding_paise - amount)
    repay = min(wallet.credit_used_paise, amount)
    wallet.credit_used_paise -= repay
    wallet.available_paise += amount - repay
    wallet.save()
    if repay: wallet_tx(wallet, "credit_repayment", -repay, f"log-credit-repay:{order.id}", "Customer delivery collection allocated to repay used credit", order, actor)
    wallet_tx(wallet, "customer_reimbursement", amount - repay, f"log-reimburse:{order.id}", "Net customer collection credited to restaurant wallet", order, actor)
    job.reimbursed_paise = amount; job.reimbursement_status = "reconciled"; job.advance_paise = 0; job.save()
    DeliverySettlement.objects.filter(order=order).update(reimbursement_status="reconciled", reimbursed_paise=amount)
    return amount

def record_cod_settlement(order, amount, actor=None):
    with transaction.atomic():
        collection = DeliveryCollection.objects.select_for_update().filter(order=order, method="cash").first()
        if not collection: raise ValidationError({"detail": "This order has no COD delivery collection."})
        due = collection.due_to_orbitdine_paise - collection.settled_paise
        if amount <= 0 or amount > due: raise ValidationError({"amount": [f"Enter an amount up to the outstanding ₹{paise_to_rupees(due):.2f}."]})
        collection.settled_paise += amount
        collection.status = "settled" if collection.settled_paise >= collection.due_to_orbitdine_paise else "partially_settled"
        collection.save()
        job = DeliveryJob.objects.select_for_update().filter(order=order).first()
        if job:
            job.cod_settled_paise = collection.settled_paise; job.cod_status = collection.status; job.save()
        audit("cod_settlement", f"COD delivery amount settled ₹{paise_to_rupees(amount):.2f}", actor, order.restaurant, order)
        reimburse_advance(order, actor)
        return job

def pricing_state():
    rows = DeliveryPricingRule.objects.filter(active=True)
    default = {"mode": "fixed", "percent": 0, "fixed": 1500, "min_fee": 0, "free_delivery_min_food": 0, "promo_label": ""}
    account = central_account()
    result = {"global": dict(default), "city": {}, "restaurant": {}, "variance_bearer": "orbitdine", "variance_tolerance_pct": account.variance_tolerance_pct}
    for r in rows:
        val = {"mode": {"percentage": "percent", "fixed": "fixed", "hybrid": "hybrid"}.get(r.fee_type, r.fee_type),
            "percent": r.percentage_bps / 100, "fixed": r.fixed_fee_paise, "min_fee": r.minimum_fee_paise,
            "free_delivery_min_food": r.free_delivery_min_food_paise, "promo_label": r.promo_label}
        if r.scope == "global": result["global"] = val; result["variance_bearer"] = r.variance_bearer
        elif r.scope == "city": result["city"][r.city] = val
        elif r.scope == "restaurant": result["restaurant"][str(r.restaurant_id)] = val
    return result

def porter_state(account=None):
    account = account or central_account()
    return {"environment": account.environment, "enabled": account.enabled,
        "api_key_masked": "••••••••" if getattr(settings, "PORTER_API_KEY", "") else "Not configured",
        "client_id_masked": "••••••••" if getattr(settings, "PORTER_CLIENT_ID", "") else "Not configured",
        "service_areas": account.service_cities, "vehicles": account.vehicles,
        "auto_book_on_ready": account.auto_book_on_ready, "booking_timeout_s": account.booking_timeout_s,
        "central_balance": account.central_balance_paise, "min_balance": account.low_balance_paise,
        "recharges": [{"id": x.id, "amount": x.amount_paise, "reference": x.reference, "at": x.created_at.isoformat()} for x in account.transactions.all()[:50]]}

def admin_state():
    account = central_account()
    wallets = list(DeliveryWallet.objects.select_related("restaurant").all())
    jobs = list(DeliveryJob.objects.select_related("order", "order__restaurant", "quote").all()[:250])
    tx = list(DeliveryWalletTransaction.objects.select_related("wallet", "wallet__restaurant", "order").all()[:300])
    apps = list(DeliveryCreditApplication.objects.select_related("restaurant").all()[:100])
    cards = DeliveryRateCard.objects.all()
    porter_cost = sum((j.actual_fare_paise or 0) for j in jobs)
    delivery_revenue = sum(max(0, j.customer_charge_paise - j.porter_quote_paise) for j in jobs if j.stage == "delivered")
    collections = list(DeliveryCollection.objects.all()[:250])
    overview = {"central_balance": account.central_balance_paise, "central_low": account.central_balance_paise < account.low_balance_paise,
        "wallet_liabilities": sum(w.available_paise + w.reserved_paise + w.outstanding_paise for w in wallets), "reserved": sum(w.reserved_paise for w in wallets),
        "outstanding": sum(w.outstanding_paise for w in wallets), "credit_limit": sum(w.credit_limit_paise for w in wallets),
        "credit_used": sum(w.credit_used_paise for w in wallets), "delivery_revenue": delivery_revenue,
        "customer_collections": sum(c.collected_paise for c in collections), "porter_expense": porter_cost,
        "active_bookings": DeliveryJob.objects.filter(stage__in=["booking_requested", "driver_assigned", "picked_up", "in_transit"]).count(),
        "low_wallets": sum(1 for w in wallets if w.available_paise <= w.low_balance_threshold_paise),
        "alerts": (["Central Porter balance is below its configured minimum."] if account.central_balance_paise < account.low_balance_paise else []) +
            [f"{w.restaurant.name} wallet is low." for w in wallets if w.status == "active" and w.available_paise <= w.low_balance_threshold_paise] +
            [f"{j.order.order_number}: {j.failure_reason}" for j in jobs if j.stage in ("booking_failed", "funding_failed") and j.failure_reason]}
    return {"version": 1, "seq": 0, "scenarios": {k: False for k in ["insufficient_balance", "credit_exceeded", "porter_unavailable", "quote_unavailable", "booking_rejected", "booking_timeout", "fare_differs", "payment_failure", "settlement_failure", "cod_partial"]},
        "failed_tx": [], "quotes": [quote_out(q) for q in DeliveryQuote.objects.order_by("-created_at")[:100]],
        "porter": porter_state(account), "wallets": [wallet_out(w) for w in wallets],
        "tx": [tx_out(t) for t in tx], "jobs": [job_out(j) for j in jobs], "credit_apps": [credit_out(a) for a in apps],
        "pricing": pricing_state(),
        "rate_cards": [{"id": c.id, "city": c.city, "vehicle": c.vehicle, "base_fare": c.base_fare_paise,
            "included_km": float(c.included_km), "per_km": c.additional_per_km_paise, "slab_from_km": float(c.slab_from_km),
            "slab_per_km": c.slab_per_km_paise, "surcharge_pct": c.surcharge_pct, "active": c.active} for c in cards],
        "collections": [{"order_id": c.order_id, "method": c.method, "expected": c.expected_paise, "collected": c.collected_paise,
            "due_to_orbitdine": c.due_to_orbitdine_paise, "settled": c.settled_paise, "collected_by": c.collected_by, "status": c.status}
            for c in DeliveryCollection.objects.select_related("order").all()[:250]],
        "settlements": [{"order_id": s.order_id, "food_proceeds": s.food_proceeds_paise, "delivery_collection": s.customer_delivery_collection_paise,
            "porter_cost": s.porter_cost_paise, "orbitdine_fee": s.orbitdine_fee_paise, "transfer_status": s.transfer_status,
            "route_transfer_id": s.route_transfer_id, "reimbursement_status": s.reimbursement_status, "reimbursed": s.reimbursed_paise}
            for s in DeliverySettlement.objects.select_related("order").all()[:250]],
        "reconciliations": [{"order_id": r.order_id, "quoted_porter_cost": r.quoted_porter_cost_paise, "actual_porter_cost": r.actual_porter_cost_paise,
            "customer_approved_charge": r.customer_approved_charge_paise, "orbitdine_fee": r.orbitdine_fee_paise, "variance": r.variance_paise,
            "variance_bearer": r.variance_bearer, "status": r.status, "note": r.note}
            for r in DeliveryReconciliation.objects.select_related("order").all()[:250]],
        "audit": [{"id": a.id, "at": a.created_at.isoformat(), "actor": a.actor.get_username() if a.actor else "system",
            "action": a.action, "detail": a.detail, "restaurant_id": a.restaurant_id, "order_id": a.order_id}
            for a in DeliveryAuditLog.objects.select_related("actor").all()[:200]], "overview": overview}
