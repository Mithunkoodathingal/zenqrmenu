from django.contrib import admin
from .models import RuntimeConfig

@admin.register(RuntimeConfig)
class RuntimeConfigAdmin(admin.ModelAdmin):
    list_display = ("demo_mode_enabled", "demo_diner_enabled", "demo_restaurant_enabled", "demo_discovery_enabled", "updated_at")
    def has_add_permission(self, request): return not RuntimeConfig.objects.exists()
    def has_delete_permission(self, request, obj=None): return False
