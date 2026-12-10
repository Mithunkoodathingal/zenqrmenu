from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from decimal import Decimal
from restaurants.models import Restaurant
from orders.models import Order
from .models import CentralProviderAccount, DeliveryRateCard, DeliveryPricingRule, DeliveryWallet, DeliveryJob
from .services import create_quote, attach_order, mark_ready, admin_state, apply_quote_to_bill

User = get_user_model()

class LogisticsServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="owner", password="test-password")
        self.restaurant = Restaurant.objects.create(owner=self.user, name="Test Kitchen", phone="9000000000", email="owner@example.com",
            city="Kozhikode", enable_delivery=True, max_delivery_km=Decimal("8"))
        self.wallet = DeliveryWallet.objects.create(restaurant=self.restaurant, available_paise=30000)
        self.central = CentralProviderAccount.current()
        self.central.central_balance_paise = 30000
        self.central.save()
        DeliveryRateCard.objects.create(city="Kozhikode", vehicle="2 Wheeler", base_fare_paise=4000,
            included_km=2, slab_from_km=5, additional_per_km_paise=1000, slab_per_km_paise=1200, minimum_fare_paise=4000)
        DeliveryPricingRule.objects.create(scope="global", fee_type="fixed", fixed_fee_paise=1500)

    def test_quote_uses_estimated_rate_card_and_integer_paise(self):
        quote = create_quote(self.restaurant, 3, 50000)
        self.assertEqual(quote.kind, "estimated")
        self.assertEqual(quote.porter_fare_paise, 5000)
        self.assertEqual(quote.fee_paise, 1500)
        self.assertEqual(quote.customer_charge_paise, 6500)
        self.assertTrue(quote.deliverable)

    def test_quote_is_bound_to_the_address_and_basket_used_to_calculate_it(self):
        quote = create_quote(self.restaurant, 3, 50000, 11.25, 75.75)
        bill = {"delivery_latitude": Decimal("11.25"), "delivery_longitude": Decimal("75.75"),
                "subtotal": Decimal("500.00"), "discount_amount": Decimal("0"), "online_discount": Decimal("0"),
                "tax_amount": Decimal("0"), "delivery_charge": Decimal("0"), "tip_amount": Decimal("0")}
        self.assertEqual(apply_quote_to_bill(self.restaurant, quote.id, bill).id, quote.id)
        bill["delivery_latitude"] = Decimal("11.30")
        with self.assertRaises(Exception):
            apply_quote_to_bill(self.restaurant, quote.id, bill)

    def test_quote_fails_funding_check_without_sufficient_wallet_or_credit(self):
        self.wallet.available_paise = 100
        self.wallet.save()
        quote = create_quote(self.restaurant, 3, 50000)
        self.assertFalse(quote.deliverable)
        self.assertIn("insufficient", quote.reason.lower())

    def test_ready_fails_closed_and_releases_reservation_until_porter_adapter_is_verified(self):
        quote = create_quote(self.restaurant, 3, 50000)
        order = Order.objects.create(restaurant=self.restaurant, branch=self.restaurant.main_branch(), number=1,
            order_number="OD-1001", order_type=Order.Type.DELIVERY, status=Order.Status.READY,
            subtotal=Decimal("500.00"), total=Decimal("565.00"), delivery_charge=Decimal("65.00"),
            payment_method=Order.PaymentMethod.CASH)
        attach_order(order, quote)
        job = mark_ready(order, self.user)
        self.wallet.refresh_from_db()
        self.assertEqual(job.stage, "booking_failed")
        self.assertEqual(self.wallet.reserved_paise, 0)
        self.assertEqual(self.wallet.available_paise, 30000)
        self.assertIn("Porter", job.failure_reason)

    def test_admin_state_contains_financial_and_pricing_contracts(self):
        state = admin_state()
        self.assertIn("porter", state)
        self.assertIn("pricing", state)
        self.assertIn("rate_cards", state)
        self.assertIn("settlements", state)
        self.assertIn("central_low", state["overview"])

