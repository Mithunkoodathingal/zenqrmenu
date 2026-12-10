import secrets
from django.db import models
from django.utils import timezone


def enquiry_reference(): return "CAT-" + secrets.token_hex(4).upper()

class CateringPackage(models.Model):
    class Pricing(models.TextChoices):
        PER_GUEST = "per_guest", "Per guest"
        PER_PACKAGE = "per_package", "Per package"
    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.CASCADE, related_name="catering_packages")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    pricing = models.CharField(max_length=16, choices=Pricing.choices, default=Pricing.PER_PACKAGE)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    serves = models.PositiveIntegerField(null=True, blank=True)
    min_guests = models.PositiveIntegerField(null=True, blank=True)
    items = models.JSONField(default=list, blank=True)
    image = models.URLField(max_length=1000, blank=True)
    is_veg = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    position = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta: ordering = ["position", "id"]

class CateringEnquiry(models.Model):
    STATUSES = [(v, v.title()) for v in ["requested", "quoted", "confirmed", "preparing", "completed", "cancelled"]]
    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.CASCADE, related_name="catering_enquiries")
    customer = models.ForeignKey("customers.CustomerProfile", on_delete=models.SET_NULL, null=True, related_name="catering_enquiries")
    reference = models.CharField(max_length=20, unique=True, default=enquiry_reference)
    packages = models.JSONField(default=list)
    event_date = models.DateField()
    event_time = models.TimeField()
    guest_count = models.PositiveIntegerField()
    venue_address = models.TextField()
    contact_name = models.CharField(max_length=150)
    contact_phone = models.CharField(max_length=25)
    contact_email = models.EmailField(blank=True)
    special_instructions = models.TextField(blank=True)
    estimated_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    quoted_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUSES, default="requested")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta: ordering = ["-created_at"]
