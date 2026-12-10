"""Tiered subscription API with one-time trial, monthly/annual checkout and safe renewal controls."""
from decimal import Decimal
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from common.tenancy import get_restaurant, require_owner
from .models import Plan, Subscription, SubscriptionInvoice, SubscriptionBillingProfile
from .services import activate, active_plan, ensure_subscription, ensure_modern_plans, billing_profile


def _tier(plan):
    name = (plan.name or "").strip().lower()
    if name in ("pro", "enterprise"): return "pro"
    if name in ("growth", "standard"): return "growth"
    return "starter"


def _epoch(value): return int(value.timestamp() * 1000) if value else 0


def plan_out(p):
    return {"id":p.id,"name":p.name,"price":float(p.price),"annual_price":float(p.price*10),
        "duration_days":p.duration_days,"table_limit":p.table_limit,"menu_item_limit":p.menu_item_limit,
        "branch_limit":p.branch_limit,"storage_limit_mb":p.storage_limit_mb,
        "features":[x.strip() for x in (p.features or "").splitlines() if x.strip()],
        "entitlements":p.entitlements or {},"popular":p.popular}


def _history(restaurant, profile):
    rows=[]
    if profile.trial_used and profile.trial_started_at:
        rows.append({"id":f"trial-{restaurant.id}","tier":"pro","cycle":"monthly","amount":0,
            "at":_epoch(profile.trial_started_at),"status":"trial","reference":"No payment required","kind":"Trial started"})
    for inv in SubscriptionInvoice.objects.filter(restaurant=restaurant).order_by("-issued_at")[:50]:
        rows.append({"id":str(inv.id),"tier":_tier(inv.plan),"cycle":inv.billing_cycle,
            "amount":int(inv.amount*100),"at":_epoch(inv.paid_at or inv.issued_at),
            "status":"paid" if inv.status==SubscriptionInvoice.Status.PAID else "failed" if inv.status==SubscriptionInvoice.Status.FAILED else "scheduled",
            "reference":inv.razorpay_payment_id or inv.razorpay_order_id,"kind":"Subscription payment"})
    return sorted(rows,key=lambda x:x["at"],reverse=True)


def _current_contract(restaurant):
    sub=ensure_subscription(restaurant); profile=billing_profile(restaurant); now=timezone.now(); plan=active_plan(restaurant)
    end = profile.trial_ends_at if sub.status==Subscription.Status.TRIALING and profile.trial_ends_at else sub.renews_at
    if sub.status==Subscription.Status.TRIALING:
        if end and end <= now:
            status="expired"; plan=Plan.objects.filter(name__iexact="Pro").first() or sub.plan
        else: status="trialing"; plan=Plan.objects.filter(name__iexact="Pro").first() or sub.plan
    elif sub.renews_at and sub.renews_at <= now and sub.plan.price>0: status="expired"
    elif sub.status==Subscription.Status.CANCELLED and sub.renews_at and sub.renews_at<=now: status="expired"
    else: status="active"
    scheduled={"tier":_tier(profile.scheduled_plan),"cycle":profile.scheduled_cycle or profile.billing_cycle} if profile.scheduled_plan else None
    can_trial = not profile.trial_used and not (sub.plan.price>0 and sub.renews_at and sub.renews_at>now)
    return {"version":1,"restaurantId":restaurant.id,"tier":_tier(plan),"cycle":profile.billing_cycle or "monthly",
        "status":status,"start":_epoch(profile.trial_started_at or sub.started_at),"end":_epoch(end),
        "trialUsed":profile.trial_used,"canStartTrial":can_trial,"autoRenew":profile.auto_renew,
        "authorized":profile.renewal_authorized,"renewalFailed":profile.renewal_failed,
        "scheduled":scheduled,"history":_history(restaurant,profile)}


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def plans(request):
    ensure_modern_plans()
    return Response([plan_out(p) for p in Plan.objects.filter(is_active=True)])


@api_view(["GET"])
def status_view(request):
    restaurant=get_restaurant(request,required=False)
    if restaurant is None: return Response({"has_subscription":False,"is_active":False,"plan":"","table_limit":0,"menu_item_limit":0})
    sub=ensure_subscription(restaurant); plan=active_plan(restaurant)
    active = plan.id==sub.plan_id or (sub.status==Subscription.Status.TRIALING and sub.renews_at and sub.renews_at>timezone.now())
    return Response({"has_subscription":True,"is_active":bool(active),"plan":plan.name.lower(),"plan_id":plan.id,
        "price":float(plan.price),"table_limit":plan.table_limit or 100000,"menu_item_limit":plan.menu_item_limit or 100000,
        "branch_limit":plan.branch_limit,"status":sub.status,"renews_at":sub.renews_at})


@api_view(["GET"])
def current(request):
    restaurant=get_restaurant(request,required=False)
    if restaurant is None:
        return Response({"version":1,"restaurantId":0,"tier":"starter","cycle":"monthly","status":"expired","start":0,"end":0,
            "trialUsed":False,"canStartTrial":False,"autoRenew":False,"authorized":False,"renewalFailed":False,"scheduled":None,"history":[],
            "plan":"","started_at":None,"renews_at":None,"days_remaining":0})
    contract=_current_contract(restaurant); sub=ensure_subscription(restaurant); plan=active_plan(restaurant)
    days=max(0,(sub.renews_at-timezone.now()).days) if sub.renews_at else None
    contract.update({"plan":plan.name,"plan_id":plan.id,"started_at":sub.started_at,"renews_at":sub.renews_at,"days_remaining":days})
    return Response(contract)


def _storage_bytes(restaurant):
    files=[restaurant.logo,restaurant.cover_image]
    files += [i.image for i in restaurant.items.exclude(image="").exclude(image=None)]
    try:
        from staff.models import StaffMember
        files += [m.profile_photo for m in StaffMember.objects.filter(restaurant=restaurant).exclude(profile_photo="").exclude(profile_photo=None)]
    except Exception: pass
    total=0
    for f in files:
        try:
            if f: total += f.size
        except (OSError,ValueError): pass
    return total


@api_view(["GET"])
def usage(request):
    restaurant=get_restaurant(request,required=False)
    if restaurant is None:
        return Response({"tables":0,"branches":0,"staff":0,"menu_items":0,"orders":0,"storage_mb":0,"marketing":0,"catering":0,
            "qr_codes":{"used":0,"limit":0},"storage":{"used_mb":0,"limit_mb":0}})
    plan=active_plan(restaurant); ent=plan.entitlements or {}
    from staff.models import StaffMember
    from orders.models import Order
    from django.utils import timezone as tz
    month_start=tz.localdate().replace(day=1)
    tables=restaurant.tables.count(); branches=restaurant.branches.count(); staff=StaffMember.objects.filter(restaurant=restaurant,is_active=True).count()
    items=restaurant.items.count(); orders=Order.objects.filter(restaurant=restaurant,created_at__date__gte=month_start,deleted_at__isnull=True).count()
    marketing=restaurant.campaigns.filter(created_at__date__gte=month_start).count(); catering=restaurant.catering_enquiries.filter(created_at__date__gte=month_start).count()
    storage_mb=round(_storage_bytes(restaurant)/1048576,2)
    return Response({"tables":tables,"branches":branches,"staff":staff,"menu_items":items,"orders":orders,
        "storage":storage_mb,"marketing":marketing,"catering":catering,
        "qr_codes":{"used":tables+2,"limit":(plan.table_limit+2) if plan.table_limit else None},
        "storage_detail":{"used_mb":storage_mb,"limit_mb":ent.get("storage",plan.storage_limit_mb)},
        "menu_items_detail":{"used":items,"limit":ent.get("menu_items",plan.menu_item_limit)}})


def _plan_from(data):
    raw=data.get("plan",data.get("plan_id"))
    if raw in (None,""): raise ValidationError({"plan":["Choose a plan."]})
    qs=Plan.objects.filter(is_active=True)
    plan=qs.filter(pk=raw).first() if str(raw).isdigit() else qs.filter(name__iexact=str(raw)).first()
    if not plan: raise ValidationError({"plan":["That plan is not available."]})
    return plan


def _cycle(value):
    cycle=str(value or "monthly").lower()
    if cycle not in ("monthly","annual"): raise ValidationError({"cycle":["Choose monthly or annual billing."]})
    return cycle


def _create_tier_payment(restaurant, plan, cycle="monthly"):
    from payments import gateway
    if plan.price<=0: raise ValidationError({"plan":["Choose a paid plan for checkout."]})
    if not (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET):
        return Response({"detail":"Platform Razorpay subscription payments are not configured."},status=503)
    cycle=_cycle(cycle)
    amount_rupees=plan.price*(Decimal("10") if cycle=="annual" else Decimal("1"))
    amount_paise=int(amount_rupees*100)
    try:
        rz=gateway.create_order(settings.RAZORPAY_KEY_ID,settings.RAZORPAY_KEY_SECRET,amount_paise,
            f"subscription-{restaurant.id}-{plan.id}-{cycle}",{"restaurant_id":str(restaurant.id),"plan_id":str(plan.id),"cycle":cycle})
    except gateway.GatewayError as exc:
        return Response({"detail":str(exc)},status=502)
    inv=SubscriptionInvoice.objects.create(restaurant=restaurant,plan=plan,amount=amount_rupees,billing_cycle=cycle,razorpay_order_id=rz["id"])
    return Response({"id":inv.id,"order_id":rz["id"],"razorpay_order_id":rz["id"],"amount":amount_paise,
        "currency":"INR","key":settings.RAZORPAY_KEY_ID,"plan":plan.name,"cycle":cycle})


@api_view(["POST"])
def create(request):
    restaurant=require_owner(request); ensure_modern_plans(); plan=_plan_from(request.data); cycle=_cycle(request.data.get("cycle"))
    if plan.price<=0:
        activate(restaurant,plan,cycle)
        return Response({"success":True,"message":f"You're now on {plan.name}."})
    return _create_tier_payment(restaurant,plan,cycle)

upgrade=create
upgrade_tier=create


@api_view(["POST"])
def verify(request):
    from payments import gateway
    restaurant=require_owner(request)
    with transaction.atomic():
        inv=get_object_or_404(SubscriptionInvoice.objects.select_for_update(),restaurant=restaurant,razorpay_order_id=str(request.data.get("razorpay_order_id") or ""))
        if inv.status==SubscriptionInvoice.Status.PAID:
            return Response({"success":True,"verified":True,"message":"Payment already verified."})
        if not gateway.signature_ok(settings.RAZORPAY_KEY_SECRET,inv.razorpay_order_id,str(request.data.get("razorpay_payment_id") or ""),request.data.get("razorpay_signature")):
            inv.status=SubscriptionInvoice.Status.FAILED; inv.save(update_fields=["status"])
            profile=billing_profile(restaurant); profile.renewal_failed=True; profile.save(update_fields=["renewal_failed","updated_at"])
            return Response({"success":False,"verified":False,"detail":"Payment signature could not be verified."},status=400)
        inv.status=SubscriptionInvoice.Status.PAID; inv.paid_at=timezone.now(); inv.razorpay_payment_id=str(request.data["razorpay_payment_id"])
        n=SubscriptionInvoice.objects.filter(status=SubscriptionInvoice.Status.PAID,paid_at__year=inv.paid_at.year).count()+1
        inv.number=f"OD-{inv.paid_at.year}-{n:05d}"; inv.save()
        activate(restaurant,inv.plan,inv.billing_cycle)
    return Response({"success":True,"verified":True,"message":f"{inv.plan.name} subscription activated."})


@api_view(["POST"])
def start_trial(request):
    restaurant=require_owner(request); ensure_modern_plans(); sub=ensure_subscription(restaurant); profile=billing_profile(restaurant)
    if profile.trial_used: raise ValidationError({"detail":"The one-time Pro trial has already been used."})
    now=timezone.now()
    if sub.plan.price>0 and sub.renews_at and sub.renews_at>now:
        raise ValidationError({"detail":"An active paid subscription cannot be replaced with a trial."})
    pro=Plan.objects.get(name="Pro"); end=now+timedelta(days=14)
    sub.plan=pro; sub.status=Subscription.Status.TRIALING; sub.started_at=now; sub.renews_at=end; sub.save()
    profile.trial_used=True; profile.trial_started_at=now; profile.trial_ends_at=end; profile.billing_cycle="monthly"; profile.auto_renew=False; profile.save()
    return Response(_current_contract(restaurant))

trial=start_trial


@api_view(["POST"])
def downgrade(request):
    restaurant=require_owner(request); ensure_modern_plans(); sub=ensure_subscription(restaurant); profile=billing_profile(restaurant)
    target=_plan_from(request.data); current_plan=active_plan(restaurant)
    if target.price>=current_plan.price: raise ValidationError({"plan":["Choose a lower-priced plan to schedule a downgrade."]})
    profile.scheduled_plan=target; profile.scheduled_cycle=_cycle(request.data.get("cycle",profile.billing_cycle)); profile.save()
    return Response(_current_contract(restaurant))


@api_view(["POST"])
def renew(request):
    restaurant=require_owner(request); sub=ensure_subscription(restaurant); profile=billing_profile(restaurant)
    expired = bool(sub.renews_at and sub.renews_at <= timezone.now())
    target = profile.scheduled_plan if expired and profile.scheduled_plan_id else sub.plan
    cycle = (profile.scheduled_cycle or profile.billing_cycle) if expired and profile.scheduled_plan_id else profile.billing_cycle
    if target.price<=0: raise ValidationError({"detail":"Choose a paid plan before renewing."})
    return _create_tier_payment(restaurant,target,cycle)


@api_view(["POST"])
def renewal_settings(request):
    restaurant=require_owner(request); profile=billing_profile(restaurant)
    enabled=bool(request.data.get("enabled",False))
    if enabled and not profile.renewal_authorized:
        return Response({"detail":"Automatic renewal is unavailable until an approved Razorpay recurring mandate and webhook flow is configured. Manual renewal remains available."},status=503)
    profile.auto_renew=enabled; profile.save(update_fields=["auto_renew","updated_at"])
    return Response(_current_contract(restaurant))


@api_view(["POST"])
def cancel(request):
    restaurant=require_owner(request); sub=ensure_subscription(restaurant); profile=billing_profile(restaurant)
    if sub.plan.price<=0: raise ValidationError({"detail":"There is no paid subscription to cancel."})
    sub.status=Subscription.Status.CANCELLED; sub.save(update_fields=["status","updated_at"])
    profile.auto_renew=False; profile.save(update_fields=["auto_renew","updated_at"])
    return Response({"success":True,"message":"Cancelled. Access remains until the current period ends.","renews_at":sub.renews_at})


@api_view(["POST"])
def renewal_settings_view(request): return renewal_settings(request)


@api_view(["POST"])
def demo_clock(request):
    if not settings.DEBUG or not request.user.is_superuser: return Response({"detail":"Not found."},status=404)
    restaurant=get_restaurant(request); sub=ensure_subscription(restaurant); profile=billing_profile(restaurant)
    action=request.data.get("action")
    if action=="expire":
        sub.renews_at=timezone.now(); sub.save(update_fields=["renews_at","updated_at"])
        if sub.status==Subscription.Status.TRIALING: profile.trial_ends_at=timezone.now(); profile.save(update_fields=["trial_ends_at","updated_at"])
    elif action=="reminder": profile.renewal_failed=True; profile.save(update_fields=["renewal_failed","updated_at"])
    else: raise ValidationError({"action":["Choose expire or reminder."]})
    return Response(_current_contract(restaurant))


@api_view(["GET"])
def invoices(request):
    restaurant=get_restaurant(request,required=False)
    if restaurant is None: return Response([])
    return Response([{"id":i.id,"number":i.number or f"Invoice {i.id}","plan":i.plan.name,
        "amount":int(i.amount*100),"currency":i.currency,"status":i.status,
        "issued_at":_epoch(i.paid_at or i.issued_at),"pdf_url":None} for i in SubscriptionInvoice.objects.filter(restaurant=restaurant).exclude(status=SubscriptionInvoice.Status.PENDING).order_by("-issued_at")[:100]])
