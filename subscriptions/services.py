"""Subscription catalog, trial lifecycle, tier enforcement and billing activation."""
from datetime import timedelta
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from dateutil.relativedelta import relativedelta

from .models import Plan, Subscription, SubscriptionBillingProfile

FREE_PLAN_DEFAULTS = {"price": 0, "duration_days": 0, "table_limit": 1, "menu_item_limit": 0, "branch_limit": 1,
    "storage_limit_mb": 200, "features": "1 table QR code\nUnlimited menu items\nDine-in ordering", "position": 0,
    "entitlements": {"tables": 1, "branches": 1, "staff": 1, "menu_items": None, "orders": 100, "storage": 200, "marketing": 0, "catering": 0}}


def free_plan():
    plan = Plan.objects.filter(name__iexact="Free", is_active=True).first()
    if plan:
        if not plan.entitlements:
            plan.entitlements = FREE_PLAN_DEFAULTS["entitlements"]
            plan.save(update_fields=["entitlements"])
        return plan
    return Plan.objects.create(name="Free", **FREE_PLAN_DEFAULTS)


def ensure_modern_plans():
    """Seed the current catalog once; existing admin-edited prices are not overwritten."""
    rows = [
        ("Starter", 999, 10, 100, 1, 100, {"tables":10,"branches":1,"staff":3,"menu_items":100,"orders":500,"storage":100,"marketing":0,"catering":0}, "QR menu\nOrders"),
        ("Growth", 2499, 30, 500, 1, 1024, {"tables":30,"branches":1,"staff":10,"menu_items":500,"orders":3000,"storage":1024,"marketing":0,"catering":0}, "QR menu\nOrders\nDelivery\nPickup\nKitchen\nInventory"),
        ("Pro", 4999, 0, 0, 10, 10240, {"tables":None,"branches":10,"staff":50,"menu_items":None,"orders":None,"storage":10240,"marketing":50,"catering":500}, "QR menu\nOrders\nDelivery\nPickup\nKitchen\nInventory\nCatering\nMarketing\nMulti-branch"),
    ]
    for pos, (name, price, tables, items, branches, storage, limits, features) in enumerate(rows, 1):
        Plan.objects.get_or_create(name=name, defaults={"price":price,"duration_days":30,"table_limit":tables,
            "menu_item_limit":items,"branch_limit":branches,"storage_limit_mb":storage,"features":features,
            "position":pos,"popular":name=="Growth","entitlements":limits})


def billing_profile(restaurant):
    profile, _ = SubscriptionBillingProfile.objects.get_or_create(restaurant=restaurant)
    return profile


def ensure_subscription(restaurant):
    """New restaurants receive a one-time 14-day Pro trial; legacy subscriptions remain unchanged."""
    existing = Subscription.objects.filter(restaurant=restaurant).select_related("plan").first()
    if existing: return existing
    ensure_modern_plans()
    pro = Plan.objects.get(name="Pro")
    now = timezone.now(); end = now + timedelta(days=14)
    sub, created = Subscription.objects.get_or_create(restaurant=restaurant, defaults={
        "plan":pro,"status":Subscription.Status.TRIALING,"started_at":now,"renews_at":end})
    if created:
        profile, _ = SubscriptionBillingProfile.objects.get_or_create(restaurant=restaurant)
        if not profile.trial_used:
            profile.trial_used=True; profile.trial_started_at=now; profile.trial_ends_at=end; profile.billing_cycle="monthly"
            profile.save(update_fields=["trial_used","trial_started_at","trial_ends_at","billing_cycle","updated_at"])
    return sub


def active_plan(restaurant):
    sub = ensure_subscription(restaurant)
    profile = billing_profile(restaurant)
    now = timezone.now()
    if sub.status == Subscription.Status.TRIALING and profile.trial_used and profile.trial_ends_at and profile.trial_ends_at > now:
        return Plan.objects.filter(name__iexact="Pro").first() or sub.plan
    if sub.plan.price > 0 and (sub.status == Subscription.Status.PAST_DUE or (sub.renews_at and sub.renews_at <= now)):
        return free_plan()
    return sub.plan


def check_limit(restaurant, kind):
    plan = active_plan(restaurant)
    key = "menu_items" if kind == "items" else kind
    ent = plan.entitlements or {}
    legacy = {"tables":plan.table_limit,"menu_items":plan.menu_item_limit,"branches":plan.branch_limit,
        "staff":0,"orders":0,"marketing":0,"catering":0}
    if key in ent:
        limit = ent[key]
    else:
        limit = legacy.get(key)
        if limit == 0: limit = None  # legacy 0 means unlimited
    if limit is None: return
    today = timezone.localdate(); month_start = today.replace(day=1)
    if key == "tables": used, label = restaurant.tables.count(), "tables"
    elif key == "menu_items": used, label = restaurant.items.count(), "menu items"
    elif key == "branches": used, label = restaurant.branches.count(), "branches"
    elif key == "staff":
        from staff.models import StaffMember
        used, label = StaffMember.objects.filter(restaurant=restaurant, is_active=True).count(), "active staff members"
    elif key == "orders":
        from orders.models import Order
        used, label = Order.objects.filter(restaurant=restaurant, created_at__date__gte=month_start, deleted_at__isnull=True).count(), "orders this month"
    elif key == "marketing":
        used, label = restaurant.campaigns.filter(created_at__date__gte=month_start).count(), "marketing campaigns this month"
    elif key == "catering":
        used, label = restaurant.catering_enquiries.filter(created_at__date__gte=month_start).count(), "catering enquiries this month"
    else: return
    if used >= int(limit):
        raise PermissionDenied(f"You've reached your {plan.name} plan limit of {limit} {label}. Upgrade your plan to continue.")


def check_feature(restaurant, feature):
    """Enforce tier feature access while remaining compatible with legacy plan names."""
    plan = active_plan(restaurant)
    name = plan.name.strip().lower()
    rank = {"free": 1, "starter": 1, "basic": 1, "growth": 2, "standard": 2, "pro": 3, "enterprise": 3}.get(name, 0)
    minimum = {"qr": 1, "tables": 1, "dinein": 1, "menu": 1, "orders": 1,
               "delivery": 2, "pickup": 2, "kitchen": 2, "inventory": 2, "recipes": 2,
               "branches": 3, "catering": 3, "marketing": 3, "support": 3}.get(str(feature).lower())
    ent = plan.entitlements or {}
    if str(feature).lower() in ent and ent[str(feature).lower()] is False:
        raise PermissionDenied(f"{feature.title()} isn't included in your {plan.name} plan. Upgrade to access this feature.")
    if minimum is not None and rank < minimum:
        # Legacy plan descriptions can explicitly grant a feature; honour that for migrated accounts.
        desc = (plan.features or "").lower()
        aliases = {"delivery": ("delivery",), "pickup": ("pickup",), "kitchen": ("kitchen",),
                   "inventory": ("inventory",), "recipes": ("recipe",), "catering": ("catering",),
                   "marketing": ("marketing",), "branches": ("branch",)}
        if not any(token in desc for token in aliases.get(str(feature).lower(), (str(feature).lower(),))):
            raise PermissionDenied(f"{feature.title()} requires the { {1:'Starter', 2:'Growth', 3:'Pro'}[minimum] } plan or above.")
    if str(feature).lower() in {"delivery", "pickup", "catering"}:
        field = {"delivery": "enable_delivery", "pickup": "enable_pickup", "catering": "catering_available"}[str(feature).lower()]
        if not getattr(restaurant, field, True):
            raise PermissionDenied(f"{feature.title()} is not enabled for this restaurant.")
    return True

def check_storage_limit(restaurant, incoming_size, replacing_file=None):
    if not restaurant.pk: return  # new restaurants are created inside the Pro trial
    plan = active_plan(restaurant)
    limit_mb = (plan.entitlements or {}).get("storage", plan.storage_limit_mb)
    if limit_mb is None: return
    files = [restaurant.logo, restaurant.cover_image]
    files += [item.image for item in restaurant.items.exclude(image="").exclude(image=None)]
    try:
        from staff.models import StaffMember
        files += [m.profile_photo for m in StaffMember.objects.filter(restaurant=restaurant).exclude(profile_photo="").exclude(profile_photo=None)]
    except Exception: pass
    used = 0
    for f in files:
        try:
            if f: used += f.size
        except (OSError, ValueError): pass
    if replacing_file:
        try: used = max(0, used - replacing_file.size)
        except (OSError, ValueError): pass
    if used + int(incoming_size or 0) > int(limit_mb) * 1024 * 1024:
        raise PermissionDenied(f"This upload exceeds your {plan.name} plan storage limit of {limit_mb} MB. Remove media or upgrade your plan.")


def activate(restaurant, plan, cycle="monthly"):
    sub = ensure_subscription(restaurant); profile = billing_profile(restaurant); now = timezone.now()
    cycle = "annual" if cycle == "annual" else "monthly"
    if plan.price == 0:
        sub.plan, sub.status, sub.started_at, sub.renews_at = plan, Subscription.Status.ACTIVE, now, None
    else:
        same_active = sub.plan_id == plan.id and sub.renews_at and sub.renews_at > now
        base = sub.renews_at if same_active else now
        sub.plan, sub.status = plan, Subscription.Status.ACTIVE
        if not same_active: sub.started_at = now
        sub.renews_at = base + relativedelta(months=12 if cycle == "annual" else 1)
    sub.save()
    profile.billing_cycle = cycle; profile.scheduled_plan = None; profile.scheduled_cycle = ""; profile.renewal_failed = False
    # A plan change never inherits an old recurring mandate or silently changes its debit amount.
    profile.auto_renew = False; profile.renewal_authorized = False
    profile.save()
    return sub
