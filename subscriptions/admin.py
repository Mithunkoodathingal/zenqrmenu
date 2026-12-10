from django.contrib import admin
from .models import Plan, Subscription, SubscriptionBillingProfile, SubscriptionInvoice

@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display=("name","price","duration_days","table_limit","menu_item_limit","branch_limit","is_active","position")
    list_editable=("price","duration_days","table_limit","menu_item_limit","branch_limit","is_active","position")
    fieldsets=((None,{"fields":("name","price","duration_days","table_limit","menu_item_limit","branch_limit","storage_limit_mb","features","entitlements","popular","is_active","position")}),)

@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display=("restaurant","plan","status","started_at","renews_at")
    list_filter=("status","plan")
    search_fields=("restaurant__name","restaurant__email")

@admin.register(SubscriptionBillingProfile)
class SubscriptionBillingProfileAdmin(admin.ModelAdmin):
    list_display=("restaurant","trial_used","billing_cycle","auto_renew","renewal_authorized","renewal_failed")
    readonly_fields=("trial_started_at","trial_ends_at","updated_at")

@admin.register(SubscriptionInvoice)
class SubscriptionInvoiceAdmin(admin.ModelAdmin):
    list_display=("number","restaurant","plan","billing_cycle","amount","status","issued_at","paid_at")
    list_filter=("status","billing_cycle","plan")
    readonly_fields=("razorpay_order_id","razorpay_payment_id","issued_at","paid_at")
