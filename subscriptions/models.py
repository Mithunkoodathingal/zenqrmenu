from django.db import models

from restaurants.models import Restaurant


class Plan(models.Model):
    """Tier configuration. Entitlement value None means unlimited; zero means disabled."""
    name = models.CharField(max_length=50, unique=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    duration_days = models.PositiveIntegerField(default=30)
    table_limit = models.PositiveIntegerField(default=1)
    menu_item_limit = models.PositiveIntegerField(default=0)
    branch_limit = models.PositiveIntegerField(default=1)
    storage_limit_mb = models.PositiveIntegerField(default=200)
    features = models.TextField(blank=True, help_text="One feature per line")
    entitlements = models.JSONField(default=dict, blank=True)
    popular = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "price"]

    def __str__(self): return self.name

    @property
    def is_free(self): return self.price == 0


class Subscription(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active"
        CANCELLED = "cancelled"
        PAST_DUE = "past_due"
        TRIALING = "trialing"

    restaurant = models.OneToOneField(Restaurant, on_delete=models.CASCADE, related_name="subscription")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    started_at = models.DateTimeField()
    renews_at = models.DateTimeField(null=True, blank=True, help_text="Empty for the free fallback plan")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self): return f"{self.restaurant} on {self.plan}"


class SubscriptionBillingProfile(models.Model):
    restaurant = models.OneToOneField(Restaurant, on_delete=models.CASCADE, related_name="billing_profile")
    trial_used = models.BooleanField(default=False)
    trial_started_at = models.DateTimeField(null=True, blank=True)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    billing_cycle = models.CharField(max_length=10, choices=[("monthly", "Monthly"), ("annual", "Annual")], default="monthly")
    auto_renew = models.BooleanField(default=False)
    renewal_authorized = models.BooleanField(default=False)
    renewal_failed = models.BooleanField(default=False)
    scheduled_plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.SET_NULL, related_name="scheduled_for_restaurants")
    scheduled_cycle = models.CharField(max_length=10, choices=[("monthly", "Monthly"), ("annual", "Annual")], blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class SubscriptionInvoice(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        PAID = "paid"
        FAILED = "failed"

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="subscription_invoices")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="invoices")
    number = models.CharField(max_length=30, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    billing_cycle = models.CharField(max_length=10, choices=[("monthly", "Monthly"), ("annual", "Annual")], default="monthly")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    razorpay_order_id = models.CharField(max_length=40, unique=True)
    razorpay_payment_id = models.CharField(max_length=40, blank=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta: ordering = ["-issued_at"]
