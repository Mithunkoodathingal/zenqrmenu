from django.urls import path
from . import views

urlpatterns = [
    path("api/logistics/quote/", views.quote),
    path("api/logistics/wallet/", views.wallet),
    path("api/logistics/wallet/recharge/", views.recharge),
    path("api/logistics/wallet/recharge/verify/", views.recharge_verify),
    path("api/logistics/wallet/credit-applications/", views.credit_application),
    path("api/logistics/orders/<int:pk>/public/", views.public_tracking),
    path("api/logistics/orders/<int:pk>/<str:action>/", views.order_action),
    path("api/admin/logistics/state/", views.admin_state),
    path("api/admin/logistics/scenarios/", views.admin_scenarios),
    path("api/admin/logistics/pricing/", views.admin_pricing),
    path("api/admin/logistics/rate-cards/", views.admin_rate_cards),
    path("api/admin/logistics/porter/", views.admin_porter),
    path("api/admin/logistics/porter/recharge/", views.admin_central_recharge),
    path("api/admin/logistics/wallets/<int:rid>/adjust/", views.admin_wallet_adjust),
    path("api/admin/logistics/wallets/<int:rid>/status/", views.admin_wallet_status),
    path("api/admin/logistics/wallets/<int:rid>/credit/", views.admin_wallet_credit),
    path("api/admin/logistics/credit-applications/<int:pk>/decide/", views.admin_decide_credit),
    path("api/admin/logistics/orders/<int:pk>/<str:action>/", views.admin_order_action),
    path("api/admin/logistics/reset/", views.admin_reset),
]
