from django.contrib import admin
from .models import (CentralProviderAccount, CentralWalletTransaction, DeliveryRateCard, DeliveryPricingRule,
    DeliveryWallet, DeliveryWalletTransaction, DeliveryCreditApplication, DeliveryQuote, DeliveryJob, DeliveryRecharge, DeliveryAuditLog, DeliverySettlement, DeliveryCollection, DeliveryReconciliation)

@admin.register(DeliveryWallet)
class DeliveryWalletAdmin(admin.ModelAdmin):
    list_display = ("restaurant", "available_paise", "reserved_paise", "outstanding_paise", "credit_limit_paise", "status")
    search_fields = ("restaurant__name", "restaurant__city")
    readonly_fields = ("updated_at",)

@admin.register(DeliveryJob)
class DeliveryJobAdmin(admin.ModelAdmin):
    list_display = ("order", "stage", "porter_quote_paise", "advance_paise", "actual_fare_paise", "updated_at")
    list_filter = ("stage", "manual", "quote_kind")
    search_fields = ("order__order_number", "provider_booking_id")
    readonly_fields = ("history", "created_at", "updated_at")

admin.site.register([CentralProviderAccount, CentralWalletTransaction, DeliveryRateCard, DeliveryPricingRule,
    DeliveryWalletTransaction, DeliveryCreditApplication, DeliveryQuote, DeliveryRecharge, DeliveryAuditLog, DeliverySettlement, DeliveryCollection, DeliveryReconciliation])
