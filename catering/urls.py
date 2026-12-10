from django.urls import path
from . import views
urlpatterns = [
    path("menu/api/restaurants/<int:restaurant_id>/catering-packages/", views.public_packages),
    path("menu/api/catering/enquiries/", views.create_enquiry),
    path("menu/api/catering/enquiries/<int:pk>/", views.customer_enquiry),
    path("menu/api/catering/owner/enquiries/", views.owner_enquiries),
    path("menu/api/catering/owner/enquiries/<int:pk>/", views.owner_enquiry_detail),
    path("menu/api/catering/owner/packages/", views.owner_packages),
    path("menu/api/catering/owner/packages/<int:pk>/", views.owner_package_detail),
]
