from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import NotAuthenticated, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from common.auth import OptionalJWTAuthentication, customer_of
from common.permissions import IsOwnerOrRole
from common.tenancy import get_restaurant, require_owner
from restaurants.models import Restaurant
from .models import CateringPackage, CateringEnquiry


def catering_allowed(restaurant):
    if not restaurant.catering_available: return False
    try:
        from subscriptions.services import active_plan
        plan = active_plan(restaurant)
        name = plan.name.strip().lower()
        features = (plan.features or "").lower()
        return name in {"pro", "enterprise"} or "catering" in features
    except Exception: return False

def package_out(p):
    return {"id":p.id, "restaurant":p.restaurant_id, "name":p.name, "description":p.description,
        "pricing":p.pricing, "price":float(p.price), "serves":p.serves, "min_guests":p.min_guests,
        "items":p.items, "image":p.image or None, "is_veg":p.is_veg, "is_active":p.is_active, "position":p.position}

def enquiry_out(e):
    return {"id":e.id, "restaurant":e.restaurant_id, "restaurant_name":e.restaurant.name, "reference":e.reference,
        "packages":e.packages, "event_date":e.event_date.isoformat(), "event_time":e.event_time.strftime("%H:%M"),
        "guest_count":e.guest_count, "venue_address":e.venue_address, "contact_name":e.contact_name,
        "contact_phone":e.contact_phone, "contact_email":e.contact_email, "special_instructions":e.special_instructions,
        "estimated_total":float(e.estimated_total), "quoted_total":float(e.quoted_total) if e.quoted_total is not None else None,
        "status":e.status, "created_at":e.created_at.isoformat()}

def package_payload(restaurant, data, obj=None):
    name=str(data.get("name", obj.name if obj else "")).strip()
    if not name: raise ValidationError({"name":["Package name is required."]})
    pricing=data.get("pricing", obj.pricing if obj else "per_package")
    if pricing not in ["per_guest", "per_package"]: raise ValidationError({"pricing":["Choose per_guest or per_package."]})
    try: price=Decimal(str(data.get("price", obj.price if obj else 0)))
    except (InvalidOperation, TypeError): raise ValidationError({"price":["Enter a valid price."]})
    if price <= 0: raise ValidationError({"price":["Price must be above zero."]})
    items=data.get("items", obj.items if obj else [])
    if not isinstance(items, list): raise ValidationError({"items":["Send a list of included items."]})
    def optional_count(key, current):
        raw = data.get(key, current)
        if raw in (None, ""): return None
        try: value = int(raw)
        except (TypeError, ValueError): raise ValidationError({key:["Enter a whole number."]})
        if value < 0 or value > 100000: raise ValidationError({key:["Enter a value between 0 and 100,000."]})
        return value
    serves = optional_count("serves", obj.serves if obj else None)
    min_guests = optional_count("min_guests", obj.min_guests if obj else None)
    try: position = int(data.get("position", obj.position if obj else 0))
    except (TypeError, ValueError): raise ValidationError({"position":["Enter a valid position."]})
    if position < 0: raise ValidationError({"position":["Position cannot be negative."]})
    if obj is None: obj=CateringPackage(restaurant=restaurant)
    obj.name=name[:120]; obj.description=str(data.get("description", obj.description if obj.pk else ""))[:2000]
    obj.pricing=pricing; obj.price=price; obj.serves=serves; obj.min_guests=min_guests
    obj.items=[str(x)[:120] for x in items[:100]]; obj.image=str(data.get("image", obj.image) or "")[:1000]
    obj.is_veg=bool(data.get("is_veg", obj.is_veg)); obj.is_active=bool(data.get("is_active", obj.is_active)); obj.position=position
    obj.save(); return obj

@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def public_packages(request, restaurant_id):
    restaurant=get_object_or_404(Restaurant, pk=restaurant_id, is_active=True, deleted_at__isnull=True)
    if not catering_allowed(restaurant): return Response([], status=200)
    return Response([package_out(p) for p in restaurant.catering_packages.filter(is_active=True)])

@api_view(["POST"])
@authentication_classes([OptionalJWTAuthentication])
@permission_classes([AllowAny])
def create_enquiry(request):
    customer=customer_of(request)
    if customer is None: raise NotAuthenticated("Sign in as a diner to send a catering enquiry.")
    if not customer.email_verified: raise PermissionDenied("Verify your email before sending a catering enquiry.")
    d=request.data
    restaurant=get_object_or_404(Restaurant, pk=d.get("restaurant"), is_active=True, deleted_at__isnull=True)
    if not catering_allowed(restaurant): raise PermissionDenied("Catering is available on the Pro plan only.")
    from subscriptions.services import check_limit, check_feature
    check_feature(restaurant, "catering")
    check_limit(restaurant, "catering")
    try:
        event_date=date.fromisoformat(str(d.get("event_date")))
        guest_count=int(d.get("guest_count"))
        event_time=datetime.strptime(str(d.get("event_time")), "%H:%M").time()
    except (ValueError, TypeError): raise ValidationError({"event_date":["Enter a valid event date and time and guest count."]})
    if event_date < timezone.localdate() or (event_date == timezone.localdate() and event_time <= timezone.localtime().time()):
        raise ValidationError({"event_date":["Choose a future event date and time."]})
    if not 1 <= guest_count <= 10000: raise ValidationError({"guest_count":["Guest count must be between 1 and 10,000."]})
    selections=d.get("packages")
    if not isinstance(selections, list) or not selections: raise ValidationError({"packages":["Choose at least one catering package."]})
    ids=[]; quantities={}
    for row in selections:
        try: pid=int(row.get("package_id")); qty=int(row.get("quantity",1))
        except (TypeError, ValueError, AttributeError): raise ValidationError({"packages":["Invalid package selection."]})
        if qty < 1 or qty > 100: raise ValidationError({"packages":["Package quantity must be 1–100."]})
        ids.append(pid); quantities[pid]=quantities.get(pid, 0) + qty
        if quantities[pid] > 100: raise ValidationError({"packages":["Combined package quantity cannot exceed 100."]})
    packages={p.id:p for p in CateringPackage.objects.filter(restaurant=restaurant, is_active=True, pk__in=ids)}
    if len(packages) != len(set(ids)): raise ValidationError({"packages":["One of the selected packages is no longer available."]})
    snapshots=[]; total=Decimal("0.00")
    for pid,qty in quantities.items():
        p=packages[pid]
        if p.min_guests and guest_count < p.min_guests: raise ValidationError({"guest_count":[f"{p.name} requires at least {p.min_guests} guests."]})
        basis=guest_count if p.pricing == "per_guest" else qty
        line=(p.price * basis * (qty if p.pricing == "per_guest" else 1)).quantize(Decimal("0.01"))
        total += line
        snapshots.append({"package_id":p.id,"name":p.name,"pricing":p.pricing,"unit_price":str(p.price),"quantity":qty,"line_total":str(line)})
    venue=str(d.get("venue_address") or "").strip(); contact=str(d.get("contact_name") or customer.name or "").strip()
    phone=str(d.get("contact_phone") or customer.phone or "").strip()
    if not venue or not contact or not phone: raise ValidationError({"venue_address":["Venue address, contact name and phone are required."]})
    enquiry=CateringEnquiry.objects.create(restaurant=restaurant, customer=customer, packages=snapshots, event_date=event_date,
        event_time=event_time, guest_count=guest_count, venue_address=venue[:2000], contact_name=contact[:150],
        contact_phone=phone[:25], contact_email=str(d.get("contact_email") or customer.email)[:254],
        special_instructions=str(d.get("special_instructions") or "")[:2000], estimated_total=total)
    return Response(enquiry_out(enquiry), status=201)

@api_view(["GET"])
@authentication_classes([OptionalJWTAuthentication])
@permission_classes([AllowAny])
def customer_enquiry(request, pk):
    customer=customer_of(request)
    if customer is None: raise NotAuthenticated("Sign in to view this catering enquiry.")
    return Response(enquiry_out(get_object_or_404(CateringEnquiry.objects.select_related("restaurant"), pk=pk, customer=customer)))

@api_view(["GET"])
@permission_classes([IsOwnerOrRole])
def owner_enquiries(request):
    restaurant=get_restaurant(request)
    return Response([enquiry_out(e) for e in restaurant.catering_enquiries.select_related("restaurant")[:300]])

@api_view(["PATCH"])
@permission_classes([IsOwnerOrRole])
def owner_enquiry_detail(request, pk):
    restaurant=require_owner(request)
    e=get_object_or_404(CateringEnquiry, pk=pk, restaurant=restaurant)
    status=request.data.get("status", e.status)
    allowed={"requested":{"quoted","cancelled"},"quoted":{"confirmed","cancelled"},"confirmed":{"preparing","cancelled"},"preparing":{"completed","cancelled"},"completed":set(),"cancelled":set()}
    if status != e.status and status not in allowed[e.status]: raise ValidationError({"status":["This catering enquiry cannot move to that status."]})
    if "quoted_total" in request.data:
        try: amount=Decimal(str(request.data["quoted_total"]))
        except (InvalidOperation, TypeError): raise ValidationError({"quoted_total":["Enter a valid amount."]})
        if amount < 0: raise ValidationError({"quoted_total":["Quote cannot be negative."]})
        e.quoted_total=amount
        if status == "requested": status="quoted"
    e.status=status; e.save()
    return Response(enquiry_out(e))

@api_view(["GET", "POST"])
@permission_classes([IsOwnerOrRole])
def owner_packages(request):
    restaurant=require_owner(request)
    if not catering_allowed(restaurant): raise PermissionDenied("Catering package management requires the Pro plan.")
    if request.method == "GET": return Response([package_out(p) for p in restaurant.catering_packages.all()])
    obj=package_payload(restaurant, request.data)
    return Response(package_out(obj), status=201)

@api_view(["PATCH", "DELETE"])
@permission_classes([IsOwnerOrRole])
def owner_package_detail(request, pk):
    restaurant=require_owner(request)
    obj=get_object_or_404(CateringPackage, pk=pk, restaurant=restaurant)
    if request.method == "DELETE": obj.delete(); return Response(status=204)
    return Response(package_out(package_payload(restaurant, request.data, obj)))
