from django.urls import path
from . import views

urlpatterns = [
    path("menu/api/analytics/<str:metric>/", views.analytics_metric),
    path("menu/api/dashboard/widgets/", views.widgets),
    path("menu/api/reports/export/", views.export),
    path("menu/api/reports/scheduled/", views.scheduled),
    path("menu/api/reports/scheduled/<int:pk>/", views.scheduled_detail),
]
