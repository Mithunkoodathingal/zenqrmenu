from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from common.views import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health),
    path("", include("accounts.urls")),
    path("", include("restaurants.urls")),
    path("", include("menu.urls")),
    path("", include("subscriptions.urls")),
    path("", include("customers.urls")),
    path("", include("coupons.urls")),
    path("", include("orders.urls")),
    path("", include("payments.urls")),
    path("", include("inventory.urls")),
    path("", include("staff.urls")),
    path("", include("delivery.urls")),
    path("", include("kitchen.urls")),
    path("", include("notifications.urls")),
    path("", include("reviews.urls")),
    path("", include("marketing.urls")),
    path("", include("analytics.urls")),
    path("", include("logistics.urls")),
    path("", include("catering.urls")),
    path("", include("common.urls")),
]

# Serve uploaded files locally only when using filesystem media storage.
# S3/R2 media is served by its configured object-storage URL.
if settings.DEBUG and not getattr(settings, "USE_S3_STORAGE", False):
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
