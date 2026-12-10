from datetime import date
from decimal import Decimal
from math import radians, sin, cos, asin, sqrt
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from common.auth import OptionalJWTAuthentication
from common.permissions import IsOwnerOrRole
from common.tenancy import get_restaurant, require_owner
from orders.models import Order
from .models import (CentralProviderAccount, DeliveryRateCard, DeliveryPricingRule, DeliveryWallet,
    DeliveryCreditApplication, DeliveryQuote, DeliveryJob, DeliveryWalletTransaction, CentralWalletTransaction)
from . import services as S

class IsSuperUser(IsAuthenticated):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and bool(request.user.is_superuser)


def _super(request):
    if not request.user.is_superuser: raise PermissionDenied("Platform administrator access is required.")

def _owned_order(request, pk):
    restaurant = get_restaurant(request)
    return get_object_or_404(Order, pk=pk, restaurant=restaurant, order_type=Order.Type.DELIVERY, deleted_at__isnull=True)

@api_view(["POST"])
@authentication_classes([OptionalJWTAuthentication])
@permission_classes([AllowAny])
def quote(request):
    try: restaurant_id = int(request.data.get("restaurant_id"))
    except (TypeError, ValueError): raise ValidationError({"restaurant_id": ["Select a restaurant."]})
    from restaurants.models import Restaurant
    restaurant = get_object_or_404(Restaurant, pk=restaurant_id, is_active=True, deleted_at__isnull=True)
    if restaurant.latitude is None or restaurant.longitude is None:
        raise ValidationError({"detail": "Restaurant map location is required before delivery quotes can be issued."})
    try:
        lat = float(request.data.get("latitude")); lng = float(request.data.get("longitude"))
        if not (-90 <= lat <= 90 and -180 <= lng <= 180): raise ValueError
    except (TypeError, ValueError):
        raise ValidationError({"latitude": ["A valid delivery address location is required."]})
    lat1, lon1, lat2, lon2 = map(radians, [float(restaurant.latitude), float(restaurant.longitude), lat, lng])
    dlat, dlon = lat2-lat1, lon2-lon1
    a = sin(dlat/2)**2 + cos(lat1)*cos(lat2)*sin(dlon/2)**2
    distance = 6371 * 2 * asin(sqrt(a))
    from subscriptions.services import check_feature
    check_feature(restaurant, "delivery")
    food_total = S.rupees_to_paise(request.data.get("food_total", 0))
    q = S.create_quote(restaurant, distance, food_total, lat, lng)
    return Response(S.quote_out(q))

@api_view(["GET"])
@permission_classes([IsOwnerOrRole])
def wallet(request):
    restaurant = get_restaurant(request)
    return Response(S.wallet_view(restaurant))
wallet.cls.allowed_roles = ["manager"]

@api_view(["POST"])
@permission_classes([IsOwnerOrRole])
def recharge(request):
    restaurant = require_owner(request)
    from subscriptions.services import check_feature
    check_feature(restaurant, "delivery")
    key = str(request.data.get("idempotency_key") or "").strip()
    if not key: raise ValidationError({"idempotency_key": ["An idempotency key is required."]})
    amount = S.rupees_to_paise(request.data.get("amount"))
    row = S.recharge_order(restaurant, amount, key)
    from django.conf import settings
    return Response({**S.wallet_view(restaurant), "recharge": {"id": row.id, "status": row.status,
        "razorpay_order_id": row.razorpay_order_id, "amount": row.amount_paise,
        "key": settings.RAZORPAY_KEY_ID}}, status=201 if row.status == "pending" else 200)

@api_view(["POST"])
@permission_classes([IsOwnerOrRole])
def recharge_verify(request):
    restaurant = require_owner(request)
    row = S.verify_recharge(restaurant, request.data)
    return Response({**S.wallet_view(restaurant), "recharge": {"id": row.id, "status": row.status}})

@api_view(["POST"])
@permission_classes([IsOwnerOrRole])
def credit_application(request):
    restaurant = require_owner(request)
    row = S.apply_credit(restaurant, S.rupees_to_paise(request.data.get("amount")), str(request.data.get("reason") or ""))
    S.audit("credit_application", f"Restaurant applied for ₹{S.paise_to_rupees(row.amount_paise):.2f} credit", request.user, restaurant)
    return Response(S.credit_out(row), status=201)

@api_view(["POST"])
@permission_classes([IsOwnerOrRole])
def order_action(request, pk, action):
    order = _owned_order(request, pk)
    if action == "ready":
        if order.status != Order.Status.READY: raise ValidationError({"detail": "Mark the order Ready before requesting a delivery booking."})
        job = S.mark_ready(order, request.user)
    elif action == "manual":
        if order.status != Order.Status.READY: raise ValidationError({"detail": "Manual delivery can be selected only after the order is READY."})
        job = S.manual_delivery(order, request.user)
    elif action == "cancel": job = S.cancel_job(order, "porter" if request.data.get("by") == "porter" else "customer", request.user)
    elif action == "advance": raise ValidationError({"detail": "Tracking updates are accepted only from verified Porter webhooks. Demo advancement is not enabled on the live API."})
    else: raise ValidationError({"detail": "Unknown delivery action."})
    return Response(S.job_out(job) if job else None)
order_action.cls.allowed_roles = ["manager", "delivery_manager"]

@api_view(["GET"])
@authentication_classes([OptionalJWTAuthentication])
@permission_classes([AllowAny])
def public_tracking(request, pk):
    order = get_object_or_404(Order, pk=pk, order_type=Order.Type.DELIVERY, deleted_at__isnull=True)
    data = S.public_tracking(order)
    if data and data.get("driver"):
        data["driver"].pop("phone", None)
        data["driver"].pop("plate", None)
    return Response(data)

# --------------------------- Super-admin endpoints ---------------------------
@api_view(["GET"])
@permission_classes([IsSuperUser])
def admin_state(request): return Response(S.admin_state())

@api_view(["PATCH"])
@permission_classes([IsSuperUser])
def admin_scenarios(request):
    if not settings.DEBUG: return Response({"detail": "Demo scenarios are disabled outside DEBUG."}, status=404)
    return Response({"detail": "Scenarios exist only in the browser demo and cannot alter live accounting."}, status=501)

@api_view(["PATCH"])
@permission_classes([IsSuperUser])
def admin_pricing(request):
    d = request.data
    if not isinstance(d, dict) or not isinstance(d.get("global"), dict): raise ValidationError({"pricing": ["Send a global pricing rule and optional city/restaurant overrides."]})
    variance_bearer = d.get("variance_bearer", "orbitdine")
    if variance_bearer not in ("orbitdine", "restaurant"):
        raise ValidationError({"variance_bearer": ["Choose orbitdine or restaurant."]})
    try: tolerance = int(d.get("variance_tolerance_pct", 0))
    except (TypeError, ValueError): raise ValidationError({"variance_tolerance_pct": ["Enter a whole percentage."]})
    if not 0 <= tolerance <= 50: raise ValidationError({"variance_tolerance_pct": ["Tolerance must be between 0 and 50 percent."]})
    rules = [d["global"], *(d.get("city") or {}).values(), *(d.get("restaurant") or {}).values()]
    if any(int(rule.get("free_delivery_min_food", 0) or 0) > 0 for rule in rules):
        raise ValidationError({"free_delivery_min_food": ["Free-delivery promotions are disabled until the subsidy payer and accounting allocation are configured."]})
    with transaction.atomic():
        DeliveryPricingRule.objects.filter(scope__in=["global", "city", "restaurant"]).delete()
        account = CentralProviderAccount.current()
        account.variance_tolerance_pct = tolerance
        account.save(update_fields=["variance_tolerance_pct", "updated_at"])
        sets = [("global", "", None, d["global"])]
        sets += [("city", city, None, rule) for city, rule in (d.get("city") or {}).items()]
        sets += [("restaurant", "", rid, rule) for rid, rule in (d.get("restaurant") or {}).items()]
        for scope, city, rid, rule in sets:
            mode = rule.get("mode", "fixed")
            DeliveryPricingRule.objects.create(scope=scope, city=city, restaurant_id=int(rid) if rid else None,
                fee_type={"percent":"percentage", "fixed":"fixed", "hybrid":"hybrid"}.get(mode, mode),
                percentage_bps=int(float(rule.get("percent", 0))*100), fixed_fee_paise=int(rule.get("fixed", 0)),
                minimum_fee_paise=int(rule.get("min_fee", 0)), free_delivery_min_food_paise=int(rule.get("free_delivery_min_food", 0)),
                promo_label=str(rule.get("promo_label") or "")[:100], variance_bearer=d.get("variance_bearer", "orbitdine"))
        S.audit("pricing_updated", "Delivery pricing and overrides updated", request.user)
    return Response(S.pricing_state())

@api_view(["PUT"])
@permission_classes([IsSuperUser])
def admin_rate_cards(request):
    rows = request.data.get("rate_cards")
    if not isinstance(rows, list): raise ValidationError({"rate_cards": ["Send a list of rate cards."]})
    with transaction.atomic():
        keep=[]
        for d in rows:
            city=str(d.get("city") or "").strip()[:80]
            if not city: raise ValidationError({"city": ["Every rate card needs a city."]})
            obj = DeliveryRateCard.objects.filter(pk=d.get("id")).first() if d.get("id") else None
            if obj is None: obj=DeliveryRateCard(city=city, vehicle=str(d.get("vehicle") or "2 Wheeler")[:30])
            obj.city=city; obj.vehicle=str(d.get("vehicle") or "2 Wheeler")[:30]
            obj.base_fare_paise=int(d.get("base_fare", 0)); obj.included_km=d.get("included_km", 2)
            obj.slab_from_km=d.get("slab_from_km", 5); obj.additional_per_km_paise=int(d.get("per_km", 0))
            obj.slab_per_km_paise=int(d.get("slab_per_km", d.get("per_km", 0))); obj.surcharge_pct=int(d.get("surcharge_pct", 0))
            obj.minimum_fare_paise=int(d.get("minimum_fare", d.get("base_fare", 0))); obj.active=bool(d.get("active", True)); obj.save(); keep.append(obj.pk)
        DeliveryRateCard.objects.exclude(pk__in=keep).delete()
        S.audit("rate_cards_updated", f"{len(keep)} delivery rate card(s) saved", request.user)
    return Response(S.admin_state()["rate_cards"])

@api_view(["PATCH"])
@permission_classes([IsSuperUser])
def admin_porter(request):
    account = CentralProviderAccount.current()
    if request.data.get("enabled") is True:
        return Response({"detail": "Porter booking cannot be enabled until Porter issues OrbitDine its official Enterprise API contract and the provider adapter is verified."}, status=503)
    if "environment" in request.data and request.data["environment"] not in ("sandbox", "production"):
        raise ValidationError({"environment": ["Choose sandbox or production."]})
    if "service_areas" in request.data and not isinstance(request.data["service_areas"], list):
        raise ValidationError({"service_areas": ["Send a list of service areas."]})
    if "vehicles" in request.data and not isinstance(request.data["vehicles"], list):
        raise ValidationError({"vehicles": ["Send a list of vehicle types."]})
    if request.data.get("auto_book_on_ready") is False:
        raise ValidationError({"auto_book_on_ready": ["OrbitDine books delivery at the order READY stage; this platform rule cannot be disabled."]})
    allowed = {"environment", "service_areas", "vehicles", "auto_book_on_ready", "booking_timeout_s", "low_balance_paise"}
    for key in allowed:
        if key in request.data:
            attr = {"service_areas": "service_cities"}.get(key, key)
            value = request.data[key]
            if key == "booking_timeout_s": value = max(5, min(120, int(value)))
            if key == "low_balance_paise": value = max(0, int(value))
            setattr(account, attr, value)
    # API credentials are never accepted from or returned to the browser.
    account.save()
    S.audit("porter_config_updated", "Central Porter configuration updated (secrets remain server-side)", request.user)
    return Response(_porter_out(account))

def _porter_out(a):
    return {"environment": a.environment, "enabled": a.enabled, "api_key_masked": "••••••••" if getattr(settings,"PORTER_API_KEY","") else "Not configured",
        "client_id_masked": "••••••••" if getattr(settings,"PORTER_CLIENT_ID","") else "Not configured", "service_areas": a.service_cities,
        "vehicles": a.vehicles, "auto_book_on_ready": a.auto_book_on_ready, "booking_timeout_s": a.booking_timeout_s,
        "central_balance": a.central_balance_paise, "min_balance": a.low_balance_paise,
        "recharges": [{"id": x.id, "amount": x.amount_paise, "reference": x.reference, "at": x.created_at.isoformat()} for x in a.transactions.all()[:50]]}

@api_view(["POST"])
@permission_classes([IsSuperUser])
def admin_central_recharge(request):
    amount=S.rupees_to_paise(request.data.get("amount")); account=S.central_credit(amount, str(request.data.get("reference") or ""), request.user)
    return Response(_porter_out(account))

@api_view(["POST"])
@permission_classes([IsSuperUser])
def admin_wallet_adjust(request, rid):
    w=get_object_or_404(DeliveryWallet, restaurant_id=rid)
    raw = request.data.get("amount", 0)
    amount = S.rupees_to_paise(abs(Decimal(str(raw))))
    if Decimal(str(raw)) < 0: amount = -amount
    w=S.admin_adjust(w, amount, str(request.data.get("reason") or ""), request.user)
    return Response(S.wallet_out(w))

@api_view(["POST"])
@permission_classes([IsSuperUser])
def admin_wallet_status(request, rid):
    w=get_object_or_404(DeliveryWallet, restaurant_id=rid)
    status=request.data.get("status")
    if status not in ["active", "suspended"]: raise ValidationError({"status": ["Choose active or suspended."]})
    if not str(request.data.get("reason") or "").strip(): raise ValidationError({"reason": ["A reason is required."]})
    w.status=status; w.save(update_fields=["status", "updated_at"])
    S.audit("wallet_status", str(request.data.get("reason")), request.user, w.restaurant)
    return Response(S.wallet_out(w))

@api_view(["POST"])
@permission_classes([IsSuperUser])
def admin_wallet_credit(request, rid):
    w=get_object_or_404(DeliveryWallet, restaurant_id=rid)
    limit=S.rupees_to_paise(request.data.get("limit")); expiry=request.data.get("expiry") or None
    if expiry:
        try: expiry=date.fromisoformat(expiry)
        except ValueError: raise ValidationError({"expiry": ["Use YYYY-MM-DD."]})
    status=request.data.get("status", "active")
    if status not in ["active", "suspended", "none"]: raise ValidationError({"status": ["Invalid credit status."]})
    if limit < w.credit_used_paise: raise ValidationError({"limit": ["Limit cannot be below current credit utilisation."]})
    w.credit_limit_paise=limit; w.credit_expiry=expiry; w.credit_status=status; w.save()
    S.audit("credit_facility_updated", "Restaurant credit facility updated", request.user, w.restaurant, metadata={"limit_paise":limit})
    return Response(S.wallet_out(w))

@api_view(["POST"])
@permission_classes([IsSuperUser])
def admin_decide_credit(request, pk):
    app=get_object_or_404(DeliveryCreditApplication, pk=pk)
    decision=request.data.get("decision")
    if decision not in ["approved", "rejected"]: raise ValidationError({"decision": ["Choose approved or rejected."]})
    limit=S.rupees_to_paise(request.data.get("limit", 0)) if decision == "approved" else 0
    if decision == "approved" and limit <= 0: raise ValidationError({"limit": ["Approved credit must be above zero."]})
    expiry=request.data.get("expiry") or None
    if expiry:
        try: expiry=date.fromisoformat(expiry)
        except ValueError: raise ValidationError({"expiry": ["Use YYYY-MM-DD."]})
    row=S.decide_credit(app, decision, limit, expiry, str(request.data.get("note") or ""), request.user)
    return Response(S.credit_out(row))

@api_view(["POST"])
@permission_classes([IsSuperUser])
def admin_order_action(request, pk, action):
    job=get_object_or_404(DeliveryJob.objects.select_related("order"), order_id=pk)
    order=job.order
    if action == "ready": result=S.mark_ready(order, request.user)
    elif action == "manual":
        if order.status != Order.Status.READY: raise ValidationError({"detail": "Manual delivery can be selected only after the order is READY."})
        result=S.manual_delivery(order, request.user)
    elif action == "cancel": result=S.cancel_job(order, "porter" if request.data.get("by")=="porter" else "customer", request.user)
    elif action == "advance": raise ValidationError({"detail": "Only verified provider webhooks may advance a live delivery."})
    elif action in ["transfer", "settle"]: return Response({"detail": "Razorpay Route marketplace settlement is not enabled. Complete Route onboarding and configure verified linked accounts before creating or settling transfers."}, status=503)
    elif action == "cod-settle":
        amount=S.rupees_to_paise(request.data.get("amount"))
        result=S.record_cod_settlement(order, amount, request.user)
    else: raise ValidationError({"detail": "Unknown action."})
    return Response(S.job_out(result))

@api_view(["POST"])
@permission_classes([IsSuperUser])
def admin_reset(request):
    return Response({"detail": "Live financial ledgers cannot be reset through the API."}, status=405)
