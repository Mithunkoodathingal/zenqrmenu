import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class CentralProviderAccount(models.Model):
    """OrbitDine's centrally funded provider account; secrets stay in environment variables."""
    provider = models.CharField(max_length=30, default="porter")
    enabled = models.BooleanField(default=False)
    central_balance_paise = models.PositiveBigIntegerField(default=0)
    low_balance_paise = models.PositiveBigIntegerField(default=500000)
    service_cities = models.JSONField(default=list, blank=True)
    vehicles = models.JSONField(default=list, blank=True)
    environment = models.CharField(max_length=12, default="sandbox")
    auto_book_on_ready = models.BooleanField(default=True)
    booking_timeout_s = models.PositiveSmallIntegerField(default=30)
    variance_tolerance_pct = models.PositiveSmallIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def current(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class CentralWalletTransaction(models.Model):
    account = models.ForeignKey(CentralProviderAccount, on_delete=models.PROTECT, related_name="transactions")
    kind = models.CharField(max_length=30)
    amount_paise = models.BigIntegerField()
    balance_after_paise = models.BigIntegerField()
    reference = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=255, blank=True)
    idempotency_key = models.CharField(max_length=100, unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)


class DeliveryRateCard(models.Model):
    city = models.CharField(max_length=80, db_index=True)
    vehicle = models.CharField(max_length=30, default="2 Wheeler")
    base_fare_paise = models.PositiveBigIntegerField(default=4000)
    included_km = models.DecimalField(max_digits=7, decimal_places=2, default=2)
    slab_from_km = models.DecimalField(max_digits=7, decimal_places=2, default=5)
    slab_per_km_paise = models.PositiveBigIntegerField(default=800)
    surcharge_pct = models.PositiveSmallIntegerField(default=0)
    additional_per_km_paise = models.PositiveBigIntegerField(default=1000)
    minimum_fare_paise = models.PositiveBigIntegerField(default=4000)
    surcharge_paise = models.PositiveBigIntegerField(default=0)
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["city", "vehicle", "id"]
        constraints = [models.UniqueConstraint(fields=["city", "vehicle"], name="log_rate_city_vehicle")]


class DeliveryPricingRule(models.Model):
    class Scope(models.TextChoices):
        GLOBAL = "global", "Global"
        CITY = "city", "City"
        RESTAURANT = "restaurant", "Restaurant"
    class FeeType(models.TextChoices):
        PERCENT = "percentage", "Percentage"
        FIXED = "fixed", "Fixed"
        HYBRID = "hybrid", "Hybrid"
    scope = models.CharField(max_length=12, choices=Scope.choices, default=Scope.GLOBAL)
    city = models.CharField(max_length=80, blank=True, db_index=True)
    restaurant = models.ForeignKey("restaurants.Restaurant", null=True, blank=True, on_delete=models.CASCADE, related_name="delivery_pricing_rules")
    fee_type = models.CharField(max_length=12, choices=FeeType.choices, default=FeeType.FIXED)
    percentage_bps = models.PositiveIntegerField(default=0, help_text="100 basis points = 1 percent")
    fixed_fee_paise = models.PositiveBigIntegerField(default=1500)
    minimum_fee_paise = models.PositiveBigIntegerField(default=0)
    maximum_fee_paise = models.PositiveBigIntegerField(null=True, blank=True)
    free_delivery_min_food_paise = models.PositiveBigIntegerField(default=0)
    promo_label = models.CharField(max_length=100, blank=True)
    variance_bearer = models.CharField(max_length=12, choices=[("orbitdine", "OrbitDine"), ("restaurant", "Restaurant")], default="orbitdine")
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)


class DeliveryWallet(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
    restaurant = models.OneToOneField("restaurants.Restaurant", on_delete=models.CASCADE, related_name="delivery_wallet")
    available_paise = models.PositiveBigIntegerField(default=0)
    reserved_paise = models.PositiveBigIntegerField(default=0)
    outstanding_paise = models.PositiveBigIntegerField(default=0)
    credit_limit_paise = models.PositiveBigIntegerField(default=0)
    credit_used_paise = models.PositiveBigIntegerField(default=0)
    credit_expiry = models.DateField(null=True, blank=True)
    credit_status = models.CharField(max_length=12, choices=[("none", "None"), ("active", "Active"), ("suspended", "Suspended")], default="none")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    low_balance_threshold_paise = models.PositiveBigIntegerField(default=50000)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def credit_remaining_paise(self):
        return max(0, self.credit_limit_paise - self.credit_used_paise) if self.credit_status == "active" and (not self.credit_expiry or self.credit_expiry >= timezone.localdate()) else 0


class DeliveryWalletTransaction(models.Model):
    TYPES = [(v, v.replace("_", " ").title()) for v in ["recharge", "reservation", "reservation_release", "porter_advance", "customer_reimbursement", "credit_utilization", "credit_repayment", "cancellation_charge", "refund_adjustment", "admin_adjustment"]]
    wallet = models.ForeignKey(DeliveryWallet, on_delete=models.PROTECT, related_name="transactions")
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="delivery_wallet_transactions")
    kind = models.CharField(max_length=30, choices=TYPES)
    amount_paise = models.BigIntegerField()
    available_after_paise = models.BigIntegerField()
    reserved_after_paise = models.BigIntegerField()
    outstanding_after_paise = models.BigIntegerField()
    credit_used_after_paise = models.BigIntegerField()
    note = models.CharField(max_length=255, blank=True)
    idempotency_key = models.CharField(max_length=120, unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at", "-id"]


class DeliveryCreditApplication(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.CASCADE, related_name="delivery_credit_applications")
    amount_paise = models.PositiveBigIntegerField()
    reason = models.TextField(max_length=1000)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    approved_limit_paise = models.PositiveBigIntegerField(null=True, blank=True)
    expiry = models.DateField(null=True, blank=True)
    decision_note = models.CharField(max_length=500, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)


class DeliveryQuote(models.Model):
    class Kind(models.TextChoices):
        LIVE = "live", "Live"
        ESTIMATED = "estimated", "Estimated"
    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.CASCADE, related_name="delivery_quotes")
    city = models.CharField(max_length=80)
    vehicle = models.CharField(max_length=30)
    distance_km = models.DecimalField(max_digits=7, decimal_places=2)
    destination_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    destination_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    food_total_paise = models.PositiveBigIntegerField(default=0)
    porter_fare_paise = models.PositiveBigIntegerField()
    fee_paise = models.PositiveBigIntegerField()
    customer_charge_paise = models.PositiveBigIntegerField()
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.ESTIMATED)
    deliverable = models.BooleanField(default=False)
    reason = models.CharField(max_length=255, blank=True)
    expires_at = models.DateTimeField()
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="delivery_quotes")
    created_at = models.DateTimeField(auto_now_add=True)


class DeliveryJob(models.Model):
    STAGES = [(v, v.replace("_", " ").title()) for v in ["quote_obtained", "order_confirmed", "preparing", "ready", "booking_requested", "driver_assigned", "picked_up", "in_transit", "delivered", "booking_failed", "funding_failed", "payment_failed", "customer_cancelled", "porter_cancelled", "manual_delivery"]]
    order = models.OneToOneField("orders.Order", on_delete=models.CASCADE, related_name="logistics_job")
    quote = models.ForeignKey(DeliveryQuote, on_delete=models.PROTECT, related_name="jobs")
    stage = models.CharField(max_length=24, choices=STAGES, default="order_confirmed", db_index=True)
    quote_kind = models.CharField(max_length=12, default="estimated")
    porter_quote_paise = models.PositiveBigIntegerField()
    fee_paise = models.PositiveBigIntegerField()
    customer_charge_paise = models.PositiveBigIntegerField()
    advance_paise = models.PositiveBigIntegerField(default=0)
    actual_fare_paise = models.PositiveBigIntegerField(null=True, blank=True)
    variance_paise = models.BigIntegerField(default=0)
    reservation_wallet_paise = models.PositiveBigIntegerField(default=0)
    reservation_credit_paise = models.PositiveBigIntegerField(default=0)
    provider_booking_id = models.CharField(max_length=100, blank=True)
    provider_status = models.CharField(max_length=30, blank=True)
    driver_name = models.CharField(max_length=100, blank=True)
    driver_phone = models.CharField(max_length=25, blank=True)
    vehicle = models.CharField(max_length=50, blank=True)
    vehicle_number = models.CharField(max_length=30, blank=True)
    eta_minutes = models.PositiveSmallIntegerField(null=True, blank=True)
    tracking_url = models.URLField(max_length=1000, blank=True)
    history = models.JSONField(default=list, blank=True)
    payment_status = models.CharField(max_length=24, default="not_started")
    transfer_status = models.CharField(max_length=24, default="not_started")
    reimbursement_status = models.CharField(max_length=24, default="not_started")
    reimbursed_paise = models.PositiveBigIntegerField(default=0)
    cod_expected_paise = models.PositiveBigIntegerField(default=0)
    cod_collected_paise = models.PositiveBigIntegerField(default=0)
    cod_due_paise = models.PositiveBigIntegerField(default=0)
    cod_settled_paise = models.PositiveBigIntegerField(default=0)
    cod_collected_by = models.CharField(max_length=100, blank=True)
    cod_status = models.CharField(max_length=24, blank=True)
    manual = models.BooleanField(default=False)
    failure_reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class DeliveryRecharge(models.Model):
    wallet = models.ForeignKey(DeliveryWallet, on_delete=models.PROTECT, related_name="recharges")
    amount_paise = models.PositiveBigIntegerField()
    idempotency_key = models.CharField(max_length=100, unique=True)
    razorpay_order_id = models.CharField(max_length=50, blank=True, unique=True)
    razorpay_payment_id = models.CharField(max_length=50, blank=True)
    status = models.CharField(max_length=12, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)


class DeliveryAuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=60)
    detail = models.CharField(max_length=500)
    restaurant = models.ForeignKey("restaurants.Restaurant", null=True, blank=True, on_delete=models.SET_NULL)
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at", "-id"]


class DeliverySettlement(models.Model):
    order = models.OneToOneField("orders.Order", on_delete=models.CASCADE, related_name="delivery_settlement")
    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.CASCADE, related_name="delivery_settlements")
    food_proceeds_paise = models.PositiveBigIntegerField(default=0)
    customer_delivery_collection_paise = models.PositiveBigIntegerField(default=0)
    porter_cost_paise = models.PositiveBigIntegerField(default=0)
    orbitdine_fee_paise = models.PositiveBigIntegerField(default=0)
    actual_porter_cost_paise = models.PositiveBigIntegerField(null=True, blank=True)
    route_transfer_id = models.CharField(max_length=100, blank=True)
    transfer_status = models.CharField(max_length=24, default="not_started")
    reimbursement_status = models.CharField(max_length=24, default="not_started")
    reimbursed_paise = models.PositiveBigIntegerField(default=0)
    settled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

class DeliveryCollection(models.Model):
    order = models.OneToOneField("orders.Order", on_delete=models.CASCADE, related_name="delivery_collection")
    method = models.CharField(max_length=12, choices=[("online", "Online"), ("cash", "Cash")])
    expected_paise = models.PositiveBigIntegerField(default=0)
    collected_paise = models.PositiveBigIntegerField(default=0)
    due_to_orbitdine_paise = models.PositiveBigIntegerField(default=0)
    settled_paise = models.PositiveBigIntegerField(default=0)
    collected_by = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=24, default="pending")
    reference = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

class DeliveryReconciliation(models.Model):
    order = models.OneToOneField("orders.Order", on_delete=models.CASCADE, related_name="delivery_reconciliation")
    quoted_porter_cost_paise = models.PositiveBigIntegerField(default=0)
    actual_porter_cost_paise = models.PositiveBigIntegerField(default=0)
    customer_approved_charge_paise = models.PositiveBigIntegerField(default=0)
    orbitdine_fee_paise = models.PositiveBigIntegerField(default=0)
    variance_paise = models.BigIntegerField(default=0)
    variance_bearer = models.CharField(max_length=12, default="orbitdine")
    status = models.CharField(max_length=20, default="pending")
    note = models.CharField(max_length=500, blank=True)
    reconciled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
