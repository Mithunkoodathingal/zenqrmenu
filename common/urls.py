from django.urls import path
from . import views

urlpatterns = [
    path("api/public/runtime-config/", views.runtime_config),
]
