from django.test import TestCase, Client, override_settings
from django.core.cache import cache
from django.urls import reverse
from django.contrib.auth.models import User
from decimal import Decimal
from unittest.mock import patch
from store.models import PromotionSetting


class OfferManagerDashboardTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.superuser = User.objects.create_superuser(
            username='admin',
            email='admin@pickpickles.com',
            password='testpassword123'
        )
        self.staff_user = User.objects.create_user(
            username='staff',
            email='staff@pickpickles.com',
            password='testpassword123',
            is_staff=True
        )
        self.view_only_user = User.objects.create_user(
            username='mitu',
            email='mitu@pickpickles.com',
            password='testpassword123',
            is_staff=True
        )

    def test_anonymous_redirected_to_login(self):
        res = self.client.get(reverse('dashboard:offer_manager'))
        self.assertEqual(res.status_code, 302)
        self.assertIn(reverse('dashboard:login'), res.url)

    def test_superuser_can_access_offer_manager(self):
        self.client.login(username='admin', password='testpassword123')
        res = self.client.get(reverse('dashboard:offer_manager'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'dashboard/offer_manager.html')
        self.assertContains(res, 'Offers & Campaign Manager')

    def test_superuser_can_save_offer_settings(self):
        self.client.login(username='admin', password='testpassword123')
        post_data = {
            'is_active': '1',
            'campaign_name': 'Ramadan Special Offer',
            'hero_badge_enabled': '1',
            'hero_badge_text': '🌙 3 Jars Flat ৳120 OFF',
            'announcement_bar_enabled': '1',
            'announcement_bar_text': '🌙 Ramadan Festival: 3 Jars Flat ৳120 OFF!',
            'bundle_discount_enabled': '1',
            'bundle_min_jars': '3',
            'bundle_discount_amount': '120.00',
            'bundle_discount_label': 'Ramadan 3-Jar ৳120 OFF',
            'bundle_apply_mode': 'EXACT',
            'standard_delivery_fee': '150.00',
            'free_delivery_enabled': '1',
            'free_delivery_min_jars': '5',
            'delivery_notice_text': 'Flat ৳150 nationwide delivery across Bangladesh.',
        }
        res = self.client.post(reverse('dashboard:offer_manager'), post_data)
        self.assertEqual(res.status_code, 302)
        self.assertRedirects(res, reverse('dashboard:offer_manager'))

        promo = PromotionSetting.get_settings()
        self.assertTrue(promo.is_active)
        self.assertEqual(promo.campaign_name, 'Ramadan Special Offer')
        self.assertEqual(promo.hero_badge_text, '🌙 3 Jars Flat ৳120 OFF')
        self.assertTrue(promo.hero_badge_enabled)
        self.assertEqual(promo.announcement_bar_text, '🌙 Ramadan Festival: 3 Jars Flat ৳120 OFF!')
        self.assertTrue(promo.bundle_discount_enabled)
        self.assertEqual(promo.bundle_min_jars, 3)
        self.assertEqual(promo.bundle_discount_amount, Decimal('120.00'))
        self.assertEqual(promo.bundle_apply_mode, 'EXACT')
        self.assertTrue(promo.free_delivery_enabled)
        self.assertEqual(promo.free_delivery_min_jars, 5)

    def test_view_only_user_cannot_save_settings(self):
        self.client.login(username='mitu', password='testpassword123')
        post_data = {
            'is_active': '0',
            'campaign_name': 'Hacked',
        }
        res = self.client.post(reverse('dashboard:offer_manager'), post_data)
        self.assertEqual(res.status_code, 302)
        
        promo = PromotionSetting.get_settings()
        self.assertNotEqual(promo.campaign_name, 'Hacked')

    def test_coupon_management_in_dashboard(self):
        from store.models import Coupon
        self.client.login(username='admin', password='testpassword123')

        # 1. Create Coupon
        create_data = {
            'action': 'create_coupon',
            'coupon_code': 'RAMADAN70',
            'discount_type': 'FIXED',
            'discount_value': '70.00',
            'min_jars': '2',
            'min_subtotal': '500.00',
            'usage_limit': '50',
            'is_active': '1',
        }
        res = self.client.post(reverse('dashboard:offer_manager'), create_data)
        self.assertEqual(res.status_code, 302)
        coupon = Coupon.objects.get(code='RAMADAN70')
        self.assertEqual(coupon.discount_value, Decimal('70.00'))
        self.assertEqual(coupon.min_jars, 2)
        self.assertEqual(coupon.min_subtotal, Decimal('500.00'))
        self.assertEqual(coupon.usage_limit, 50)
        self.assertTrue(coupon.is_active)

        # 2. Toggle Coupon (Deactivate)
        res_toggle = self.client.post(reverse('dashboard:offer_manager'), {
            'action': 'toggle_coupon',
            'coupon_id': str(coupon.id)
        })
        self.assertEqual(res_toggle.status_code, 302)
        coupon.refresh_from_db()
        self.assertFalse(coupon.is_active)

        # 3. Delete Coupon
        res_del = self.client.post(reverse('dashboard:offer_manager'), {
            'action': 'delete_coupon',
            'coupon_id': str(coupon.id)
        })
        self.assertEqual(res_del.status_code, 302)
        self.assertFalse(Coupon.objects.filter(code='RAMADAN70').exists())


@override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY='')
class DashboardLoginRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.login_url = reverse('dashboard:login')
        self.staff_user = User.objects.create_user(
            username='manager',
            email='manager@pickpickles.com',
            password='correct-password-123',
            is_staff=True,
        )

    def tearDown(self):
        cache.clear()

    def test_failed_attempts_warning_and_lockout_after_five_attempts(self):
        res_get = self.client.get(self.login_url)
        self.assertEqual(res_get.status_code, 200)
        self.assertFalse(res_get.context['is_locked'])
        self.assertEqual(res_get.context['failed_attempts'], 0)
        self.assertEqual(res_get.context['remaining_attempts'], 5)

        for attempt in range(1, 5):
            res = self.client.post(self.login_url, {
                'username': 'manager',
                'password': 'wrong-password',
            })
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.context['is_locked'])
            self.assertEqual(res.context['failed_attempts'], attempt)
            self.assertEqual(res.context['remaining_attempts'], 5 - attempt)
            self.assertEqual(res.context['max_attempts'], 5)
            self.assertContains(res, f'{5 - attempt} left')

        # 4th attempt should show Final Attempt Remaining
        self.assertContains(res, 'Final Attempt Remaining')

        # Subsequent GET preserves failed attempt warning
        res_get_warn = self.client.get(self.login_url)
        self.assertEqual(res_get_warn.context['failed_attempts'], 4)
        self.assertEqual(res_get_warn.context['remaining_attempts'], 1)

        # 5th failed attempt triggers 15-minute lockout immediately
        res_lock = self.client.post(self.login_url, {
            'username': 'manager',
            'password': 'wrong-password',
        })
        self.assertEqual(res_lock.status_code, 200)
        self.assertTrue(res_lock.context['is_locked'])
        self.assertEqual(res_lock.context['failed_attempts'], 5)
        self.assertEqual(res_lock.context['remaining_attempts'], 0)
        self.assertEqual(res_lock.context['remaining_lock_minutes'], 15)
        self.assertGreater(res_lock.context['remaining_lock_seconds'], 890)
        self.assertContains(res_lock, 'Security Lockout Active')

        # Even valid credentials cannot bypass active lockout
        res_blocked = self.client.post(self.login_url, {
            'username': 'manager',
            'password': 'correct-password-123',
        })
        self.assertEqual(res_blocked.status_code, 200)
        self.assertTrue(res_blocked.context['is_locked'])

    def test_valid_login_clears_failed_attempt_counter(self):
        self.client.post(self.login_url, {'username': 'manager', 'password': 'wrong-password'})
        self.client.post(self.login_url, {'username': 'manager', 'password': 'wrong-password'})

        res_ok = self.client.post(self.login_url, {
            'username': 'manager',
            'password': 'correct-password-123',
        }, follow=True)
        self.assertRedirects(res_ok, reverse('dashboard:index'))
        self.assertNotContains(res_ok, 'Invalid credentials')
        self.assertNotContains(res_ok, 'Too many failed login attempts')

        self.client.logout()
        res_after = self.client.get(self.login_url)
        self.assertEqual(res_after.context['failed_attempts'], 0)
        self.assertFalse(res_after.context['is_locked'])

    @patch('store.security.verify_cloudflare_turnstile', return_value=(False, 'Verification failed'))
    def test_turnstile_error_displayed_in_context(self, _mock_verify):
        res = self.client.post(self.login_url, {
            'username': 'manager',
            'password': 'correct-password-123',
        })
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['turnstile_error'], 'Verification failed')
        self.assertContains(res, 'Verification failed')


class ManualOrderOfferAndCouponTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser(
            username='admin_manual',
            email='admin_manual@pickpickles.com',
            password='testpassword123',
        )
        self.client.login(username='admin_manual', password='testpassword123')
        from store.models import Category, Product
        self.category = Category.objects.create(name='Pickles', slug='pickles')
        self.product = Product.objects.create(
            category=self.category,
            name='Garlic Pickle',
            slug='garlic-pickle-manual',
            price_bdt=Decimal('450.00'),
            stock_count=20,
            jar_weight_grams=600,
        )

    def test_manual_order_respects_offer_toggle_and_applies_coupon(self):
        from store.models import Coupon, Order

        promo = PromotionSetting.get_settings()
        promo.is_active = True
        promo.bundle_discount_enabled = True
        promo.bundle_min_jars = 2
        promo.bundle_discount_amount = Decimal('100.00')
        promo.bundle_apply_mode = 'EXACT'
        promo.standard_delivery_fee = Decimal('150.00')
        promo.free_delivery_enabled = True
        promo.free_delivery_min_jars = 4
        promo.save()

        coupon = Coupon.objects.create(
            code='MANUAL50',
            discount_type='FIXED',
            discount_value=Decimal('50.00'),
            min_jars=2,
            is_active=True,
        )

        # 1. Orders list renders live offer config and active coupons for manual modal
        res_list = self.client.get(reverse('dashboard:orders'))
        self.assertEqual(res_list.status_code, 200)
        self.assertContains(res_list, 'MANUAL50')
        self.assertIn('manual_offer_config_json', res_list.context)

        # 2. Manual order with 2 jars + active offer + coupon
        res_create = self.client.post(reverse('dashboard:create_manual_order'), {
            'customer_name': 'Test Buyer',
            'customer_phone': '01711112222',
            'delivery_address': 'Mirpur 10',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'product_id': [str(self.product.id)],
            'quantity': ['2'],
            'coupon_code': 'manual50',
            'apply_offers_present': '1',
            'apply_offers': '1',
        })
        self.assertEqual(res_create.status_code, 302)
        order1 = Order.objects.order_by('-id').first()
        self.assertEqual(order1.subtotal, Decimal('900.00'))
        self.assertEqual(order1.discount_amount, Decimal('150.00'))  # 100 bundle + 50 coupon
        self.assertEqual(order1.coupon_code, 'MANUAL50')
        self.assertEqual(order1.delivery_fee, Decimal('150.00'))
        self.assertEqual(order1.total_amount, Decimal('900.00'))
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 1)

        # 3. When bundle offer is turned OFF in Offer Manager, 2-jar order gets 0 bundle discount
        promo.bundle_discount_enabled = False
        promo.save()
        res_off = self.client.post(reverse('dashboard:create_manual_order'), {
            'customer_name': 'Test Buyer 2',
            'customer_phone': '01711113333',
            'delivery_address': 'Dhanmondi',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'product_id': [str(self.product.id)],
            'quantity': ['2'],
        })
        self.assertEqual(res_off.status_code, 302)
        order2 = Order.objects.order_by('-id').first()
        self.assertEqual(order2.discount_amount, Decimal('0.00'))
        self.assertEqual(order2.total_amount, Decimal('1050.00'))

        # 4. Advance Payment (BKASH) gets 5% discount in manual order too
        promo.advance_payment_discount_enabled = True
        promo.advance_payment_discount_percent = Decimal('5.00')
        promo.save()
        res_adv = self.client.post(reverse('dashboard:create_manual_order'), {
            'customer_name': 'Advance Buyer',
            'customer_phone': '01711114444',
            'delivery_address': 'Uttara 7',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'BKASH',
            'product_id': [str(self.product.id)],
            'quantity': ['2'],
            'apply_offers_present': '1',
            'apply_offers': '1',
        })
        self.assertEqual(res_adv.status_code, 302)
        order_adv = Order.objects.order_by('-id').first()
        self.assertEqual(order_adv.discount_amount, Decimal('45.00'))  # 5% of 900.00
        self.assertEqual(order_adv.total_amount, Decimal('1005.00'))  # 900 - 45 + 150

        # 5. Offer manager saves advance payment offer toggle & percent
        res_offer = self.client.post(reverse('dashboard:offer_manager'), {
            'is_active': '1',
            'campaign_name': 'Advance Campaign',
            'bundle_min_jars': '2',
            'bundle_discount_amount': '100',
            'bundle_apply_mode': 'EXACT',
            'standard_delivery_fee': '150',
            'free_delivery_min_jars': '4',
            'advance_payment_discount_enabled': '1',
            'advance_payment_discount_percent': '5',
            'advance_payment_discount_label': '5% Advance Payment OFF',
        })
        self.assertEqual(res_offer.status_code, 302)
        promo.refresh_from_db()
        self.assertTrue(promo.advance_payment_discount_enabled)
        self.assertEqual(promo.advance_payment_discount_percent, Decimal('5.00'))

    def test_dashboard_index_shows_jars_sold_and_queue_jars(self):
        """Dashboard KPI tiles display accurate delivered (sold) jars & active queue jars, excluding cancelled/deleted."""
        from store.models import Order, OrderItem
        # Create orders: 1 DELIVERED (3 jars), 1 PENDING UNPAID (2 jars), 1 CANCELLED (5 jars), 1 SOFT-DELETED (4 jars)
        o_del = Order.objects.create(
            customer_name='Delivered Buyer',
            customer_phone='01710000001',
            delivery_address='Dhaka',
            delivery_city='Dhaka',
            order_status='DELIVERED',
            subtotal=Decimal('1350.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('1500.00'),
        )
        OrderItem.objects.create(order=o_del, product=self.product, product_name=self.product.name, quantity=3, unit_price=Decimal('450.00'), total_price=Decimal('1350.00'))

        o_queue = Order.objects.create(
            customer_name='Queue Buyer',
            customer_phone='01710000002',
            delivery_address='Dhaka',
            delivery_city='Dhaka',
            order_status='PENDING',
            payment_status='UNPAID',
            subtotal=Decimal('900.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('1050.00'),
        )
        OrderItem.objects.create(order=o_queue, product=self.product, product_name=self.product.name, quantity=2, unit_price=Decimal('450.00'), total_price=Decimal('900.00'))

        o_cancel = Order.objects.create(
            customer_name='Cancelled Buyer',
            customer_phone='01710000003',
            delivery_address='Dhaka',
            delivery_city='Dhaka',
            order_status='CANCELLED',
            payment_status='PAID',
            subtotal=Decimal('2250.00'),
            delivery_fee=Decimal('0.00'),
            total_amount=Decimal('2250.00'),
        )
        OrderItem.objects.create(order=o_cancel, product=self.product, product_name=self.product.name, quantity=5, unit_price=Decimal('450.00'), total_price=Decimal('2250.00'))

        o_deleted = Order.objects.create(
            customer_name='Deleted Buyer',
            customer_phone='01710000004',
            delivery_address='Dhaka',
            delivery_city='Dhaka',
            order_status='DELIVERED',
            is_deleted=True,
            subtotal=Decimal('1800.00'),
            delivery_fee=Decimal('0.00'),
            total_amount=Decimal('1800.00'),
        )
        OrderItem.objects.create(order=o_deleted, product=self.product, product_name=self.product.name, quantity=4, unit_price=Decimal('450.00'), total_price=Decimal('1800.00'))

        res = self.client.get(reverse('dashboard:index'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['delivered_jars_sold'], 3)
        self.assertEqual(res.context['pipeline_jars_sold'], 2)
        self.assertEqual(res.context['total_jars_sold'], 5)
        self.assertContains(res, 'Total Jars Sold')
        self.assertContains(res, 'In Queue')

    def test_toggle_show_stock_count_displays_on_homepage_only_when_active(self):
        """Admin can toggle remaining jar display per specific product; homepage shows count only when enabled."""
        from store.models import Product

        other = Product.objects.create(
            category=self.category,
            name='Hidden Stock Jar',
            slug='hidden-stock-jar',
            price_bdt=Decimal('400.00'),
            stock_count=17,
            is_in_stock=True,
            show_stock_count=False,
        )
        self.product.stock_count = 4
        self.product.is_in_stock = True
        self.product.show_stock_count = False
        self.product.save()

        # Initially neither jar shows remaining count on homepage
        home_before = self.client.get(reverse('store:index'))
        self.assertEqual(home_before.status_code, 200)
        self.assertNotContains(home_before, 'Only 4 Jars Left')
        self.assertNotContains(home_before, '17 Jars Left')

        # Toggle ON for self.product via Edit Product form inside Stock Manager
        res_edit_on = self.client.post(reverse('dashboard:stock_manager'), {
            'action': 'edit_product',
            'product_id': self.product.id,
            'name': self.product.name,
            'price_bdt': str(self.product.price_bdt),
            'stock_count': '4',
            'is_in_stock': 'on',
            'show_stock_count': 'on',
        })
        self.assertEqual(res_edit_on.status_code, 302)
        self.product.refresh_from_db()
        other.refresh_from_db()
        self.assertTrue(self.product.show_stock_count)
        self.assertFalse(other.show_stock_count)

        # Homepage & product detail now show remaining jars ONLY for self.product
        home_after = self.client.get(reverse('store:index'))
        self.assertContains(home_after, 'Only 4 Jars Left')
        self.assertNotContains(home_after, '17 Jars Left')

        detail_after = self.client.get(reverse('store:product_detail', args=[self.product.slug]))
        self.assertContains(detail_after, 'Only 4 Jars Left')

        # Uncheck via Edit Product form -> hides from homepage
        self.client.post(reverse('dashboard:stock_manager'), {
            'action': 'edit_product',
            'product_id': self.product.id,
            'name': self.product.name,
            'price_bdt': str(self.product.price_bdt),
            'stock_count': '4',
            'is_in_stock': 'on',
        })
        home_off = self.client.get(reverse('store:index'))
        self.assertNotContains(home_off, 'Only 4 Jars Left')

    def test_admin_can_manually_edit_order_items_prices_and_stock(self):
        """Admin can edit customer, items (add/remove/qty/price), discount, delivery fee, and packed stock reconciles cleanly."""
        from store.models import Order, OrderItem, Product
        from dashboard.models import StockLog

        extra_product = Product.objects.create(
            category=self.category,
            name='Garlic Chili Jar',
            slug='garlic-chili-jar',
            price_bdt=Decimal('500.00'),
            stock_count=20,
            is_in_stock=True,
        )
        self.product.stock_count = 30
        self.product.save(update_fields=['stock_count'])

        # Create a PACKING order (already deducted stock: product=3 jars, extra_product=2 jars)
        order = Order.objects.create(
            customer_name='Old Customer',
            customer_phone='01712345678',
            delivery_address='Old Road 1',
            delivery_city='Dhaka',
            delivery_zone='INSIDE_DHAKA',
            order_status='PACKING',
            payment_method='COD',
            payment_status='UNPAID',
            subtotal=Decimal('2350.00'),
            discount_amount=Decimal('50.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('2450.00'),
        )
        item1 = OrderItem.objects.create(
            order=order, product=self.product, product_name=self.product.name,
            unit_price=Decimal('450.00'), quantity=3, total_price=Decimal('1350.00'),
        )
        item2 = OrderItem.objects.create(
            order=order, product=extra_product, product_name=extra_product.name,
            unit_price=Decimal('500.00'), quantity=2, total_price=Decimal('1000.00'),
        )

        # GET order detail shows Edit Order button & modal
        detail_res = self.client.get(reverse('dashboard:order_detail', args=[order.order_number]))
        self.assertEqual(detail_res.status_code, 200)
        self.assertContains(detail_res, 'Edit Order')
        self.assertContains(detail_res, 'editOrderModal')

        # Admin edits: item1 qty 3->5 @ custom 400, item2 qty 2->1 @ 500, discount 100, delivery 0
        post_res = self.client.post(reverse('dashboard:edit_order_manual', args=[order.order_number]), {
            'customer_name': 'Updated Customer',
            'customer_phone': '01812345678',
            'delivery_address': 'New Banani Road 11',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'existing_item_id': [str(item1.id), str(item2.id)],
            'product_id': [str(self.product.id), str(extra_product.id)],
            'quantity': ['5', '1'],
            'unit_price': ['400.00', '500.00'],
            'discount_amount': '100.00',
            'coupon_code': 'VIP100',
            'delivery_fee': '0.00',
            'order_status': 'PACKING',
            'payment_method': 'BKASH',
            'payment_status': 'PAID',
            'payment_trx_id': 'TRX999',
            'customer_notes': 'Updated note',
        })
        self.assertEqual(post_res.status_code, 302)

        order.refresh_from_db()
        self.product.refresh_from_db()
        extra_product.refresh_from_db()

        self.assertEqual(order.customer_name, 'Updated Customer')
        self.assertEqual(order.delivery_address, 'New Banani Road 11')
        self.assertEqual(order.subtotal, Decimal('2500.00'))  # (5*400) + (1*500)
        self.assertEqual(order.discount_amount, Decimal('100.00'))
        self.assertEqual(order.delivery_fee, Decimal('0.00'))
        self.assertEqual(order.total_amount, Decimal('2400.00'))
        self.assertEqual(order.coupon_code, 'VIP100')
        self.assertEqual(order.payment_method, 'BKASH')
        self.assertEqual(order.payment_status, 'PAID')
        self.assertEqual(order.items.count(), 2)

        # Packed stock deltas: self.product +2 jars packed => 30-2 = 28; extra_product -1 jar removed => 20+1 = 21
        self.assertEqual(self.product.stock_count, 28)
        self.assertEqual(extra_product.stock_count, 21)
        self.assertTrue(StockLog.objects.filter(order=order, product=self.product, quantity_delta=-2).exists())
        self.assertTrue(StockLog.objects.filter(order=order, product=extra_product, quantity_delta=1).exists())

    def test_view_only_user_cannot_manually_edit_order(self):
        """View-only staff user (mitu) cannot edit orders manually via edit_order_manual."""
        from store.models import Order, OrderItem

        User.objects.create_user(
            username='mitu',
            email='mitu@pickpickles.com',
            password='mitupassword123',
            is_staff=True,
        )
        order = Order.objects.create(
            customer_name='Protected Buyer',
            customer_phone='01799998888',
            delivery_address='Dhanmondi',
            delivery_city='Dhaka',
            order_status='CONFIRMED',
            subtotal=Decimal('450.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('600.00'),
        )
        item = OrderItem.objects.create(
            order=order, product=self.product, product_name=self.product.name,
            unit_price=Decimal('450.00'), quantity=1, total_price=Decimal('450.00'),
        )

        self.client.logout()
        self.client.login(username='mitu', password='mitupassword123')

        res = self.client.post(reverse('dashboard:edit_order_manual', args=[order.order_number]), {
            'customer_name': 'Hacked Name',
            'customer_phone': '01700000000',
            'delivery_address': 'Elsewhere',
            'delivery_city': 'Dhaka',
            'existing_item_id': [str(item.id)],
            'product_id': [str(self.product.id)],
            'quantity': ['3'],
            'unit_price': ['100.00'],
            'discount_amount': '0.00',
            'delivery_fee': '0.00',
        })
        self.assertEqual(res.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.customer_name, 'Protected Buyer')
        self.assertEqual(order.total_amount, Decimal('600.00'))
        self.assertEqual(order.items.first().quantity, 1)

    def test_offer_manager_saves_zone_and_per_jar_delivery_fees_and_updates_manual_order(self):
        """Offer Manager saves Inside/Outside Dhaka base + per-jar fees and manual order creation applies them dynamically."""
        from store.models import Order

        res_save = self.client.post(reverse('dashboard:offer_manager'), {
            'is_active': '1',
            'campaign_name': 'Zone Delivery Test',
            'bundle_min_jars': '2',
            'bundle_discount_amount': '100',
            'bundle_apply_mode': 'EXACT',
            'inside_dhaka_delivery_fee': '80',
            'inside_dhaka_extra_per_jar': '20',
            'outside_dhaka_delivery_fee': '130',
            'outside_dhaka_extra_per_jar': '25',
            'extra_jar_start_from': '5',
            'free_delivery_enabled': '1',
            'free_delivery_min_jars': '4',
            'free_delivery_apply_mode': 'EXACT',
            'delivery_notice_text': '',
        })
        self.assertEqual(res_save.status_code, 302)

        promo = PromotionSetting.get_settings()
        self.assertEqual(promo.inside_dhaka_delivery_fee, Decimal('80.00'))
        self.assertEqual(promo.inside_dhaka_extra_per_jar, Decimal('20.00'))
        self.assertEqual(promo.outside_dhaka_delivery_fee, Decimal('130.00'))
        self.assertEqual(promo.outside_dhaka_extra_per_jar, Decimal('25.00'))
        self.assertEqual(promo.extra_jar_start_from, 5)
        self.assertEqual(promo.standard_delivery_fee, Decimal('130.00'))

        # 3-jar manual order Inside Dhaka -> Base only (80.00)
        res_dhaka = self.client.post(reverse('dashboard:create_manual_order'), {
            'customer_name': 'Dhaka Buyer',
            'customer_phone': '01711223344',
            'delivery_address': 'Uttara Sector 7',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'product_id': [str(self.product.id)],
            'quantity': ['3'],
        })
        self.assertEqual(res_dhaka.status_code, 302)
        self.assertEqual(Order.objects.order_by('-id').first().delivery_fee, Decimal('80.00'))

        # 4-jar manual order Outside Dhaka -> Exact 4 Jars = FREE (0.00)
        self.client.post(reverse('dashboard:create_manual_order'), {
            'customer_name': 'Four Jar Exact',
            'customer_phone': '01711223355',
            'delivery_address': 'Agrabad',
            'delivery_city': 'Chattogram',
            'delivery_zone': 'OUTSIDE_DHAKA',
            'product_id': [str(self.product.id)],
            'quantity': ['4'],
        })
        self.assertEqual(Order.objects.order_by('-id').first().delivery_fee, Decimal('0.00'))

        # 5-jar manual order Inside Dhaka -> Base + 1x Extra = 80 + 20 = 100.00
        self.client.post(reverse('dashboard:create_manual_order'), {
            'customer_name': 'Five Jar Dhaka',
            'customer_phone': '01711223366',
            'delivery_address': 'Mirpur',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'product_id': [str(self.product.id)],
            'quantity': ['5'],
        })
        self.assertEqual(Order.objects.order_by('-id').first().delivery_fee, Decimal('100.00'))

        # 6-jar manual order Outside Dhaka -> Base + 2x Extra = 130 + 2*25 = 180.00
        self.client.post(reverse('dashboard:create_manual_order'), {
            'customer_name': 'Six Jar Sylhet',
            'customer_phone': '01811223344',
            'delivery_address': 'Zindabazar',
            'delivery_city': 'Sylhet',
            'delivery_zone': 'OUTSIDE_DHAKA',
            'product_id': [str(self.product.id)],
            'quantity': ['6'],
        })
        self.assertEqual(Order.objects.order_by('-id').first().delivery_fee, Decimal('180.00'))

    def test_offer_manager_saves_dynamic_delivery_timelines_across_storefront_and_whatsapp(self):
        """Offer Manager dynamically updates Inside/Outside Dhaka delivery timelines across pages and WhatsApp confirmation."""
        from store.models import Order

        res_save = self.client.post(reverse('dashboard:offer_manager'), {
            'is_active': '1',
            'campaign_name': 'Fast Delivery Timeline Test',
            'bundle_min_jars': '2',
            'bundle_discount_amount': '100',
            'bundle_apply_mode': 'EXACT',
            'inside_dhaka_delivery_fee': '70',
            'inside_dhaka_extra_per_jar': '0',
            'inside_dhaka_delivery_days': '1–2 Days',
            'outside_dhaka_delivery_fee': '130',
            'outside_dhaka_extra_per_jar': '0',
            'outside_dhaka_delivery_days': '3–4 Days',
            'extra_jar_start_from': '5',
            'free_delivery_enabled': '1',
            'free_delivery_min_jars': '4',
            'free_delivery_apply_mode': 'AT_LEAST',
        })
        self.assertEqual(res_save.status_code, 302)

        promo = PromotionSetting.get_settings()
        self.assertEqual(promo.dhaka_eta_display, '1–2 Days')
        self.assertEqual(promo.outside_eta_display, '3–4 Days')
        self.assertEqual(promo.dhaka_eta_compact, '1–2d')
        self.assertEqual(promo.outside_eta_compact, '3–4d')
        self.assertEqual(promo.combined_eta_range, '1–4 Days')

        # Homepage & Footer reflect dynamic delivery days
        home_res = self.client.get(reverse('store:index'))
        self.assertEqual(home_res.status_code, 200)
        self.assertContains(home_res, 'Dhaka 1–2 Days • Outside 3–4 Days')
        self.assertContains(home_res, '1–2 days inside Dhaka')
        self.assertContains(home_res, '3–4 days outside Dhaka')

        # Add item to cart and verify Cart & Checkout pages reflect dynamic delivery days
        self.client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 1})
        cart_res = self.client.get(reverse('store:cart_view'))
        self.assertContains(cart_res, 'Dhaka: 1–2 days • Outside: 3–4 days')

        checkout_res = self.client.get(reverse('store:checkout'))
        self.assertContains(checkout_res, '(1–2 days)')

        # WhatsApp confirmation message uses zone-specific dynamic delivery days
        dhaka_order = Order.objects.create(
            customer_name='Timeline Dhaka',
            customer_phone='01711001122',
            delivery_address='Banani',
            delivery_city='Dhaka',
            delivery_zone='INSIDE_DHAKA',
            subtotal=Decimal('450.00'),
            delivery_fee=Decimal('70.00'),
            total_amount=Decimal('520.00'),
        )
        self.assertIn('1–2 days', dhaka_order.get_whatsapp_order_confirmation_message())

        outside_order = Order.objects.create(
            customer_name='Timeline Outside',
            customer_phone='01711001133',
            delivery_address='Agrabad',
            delivery_city='Chattogram',
            delivery_zone='OUTSIDE_DHAKA',
            subtotal=Decimal('450.00'),
            delivery_fee=Decimal('130.00'),
            total_amount=Decimal('580.00'),
        )
        self.assertIn('3–4 days', outside_order.get_whatsapp_order_confirmation_message())

    def test_stock_out_mode_blocks_ordering_more_than_remaining_stock(self):
        """When stock_count=1 and allow_preorder=False (Stock Out mode), adding or checking out 3 jars is strictly blocked."""
        import json
        from store.models import Order

        self.product.name = 'Pickled Apple'
        self.product.stock_count = 1
        self.product.allow_preorder = False
        self.product.is_in_stock = True
        self.product.save()

        # 1. Trying to add 3 jars via AJAX when only 1 is in stock -> HTTP 400 blocked
        res_add_3 = self.client.post(
            reverse('store:cart_add', args=[self.product.id]),
            {'quantity': 3},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(res_add_3.status_code, 400)
        self.assertFalse(res_add_3.json()['success'])

        # 2. Adding 1 jar succeeds
        res_add_1 = self.client.post(
            reverse('store:cart_add', args=[self.product.id]),
            {'quantity': 1},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(res_add_1.status_code, 200)
        self.assertEqual(res_add_1.json()['cart_total_items'], 1)

        # 3. Trying to increase from 1 -> 2 via Cart '+' button -> blocked at 1
        res_inc = self.client.post(
            reverse('store:cart_update_ajax'),
            data=json.dumps({'action': 'increase', 'item_key': str(self.product.id)}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(res_inc.status_code, 200)
        self.assertFalse(res_inc.json()['success'])

        # 4. Even if session already had 3 jars from before stock dropped to 1, checkout blocks & clamps cart to 1
        sess = self.client.session
        sess['pickpickles_cart'][str(self.product.id)]['quantity'] = 3
        sess.save()

        before_orders = Order.objects.count()
        res_checkout = self.client.post(reverse('store:checkout'), {
            'customer_name': 'Apple Buyer',
            'customer_phone': '01711998877',
            'delivery_address': 'Dhanmondi 27',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
        })
        self.assertRedirects(res_checkout, reverse('store:cart_view'))
        self.assertEqual(Order.objects.count(), before_orders)
        self.assertEqual(self.client.session['pickpickles_cart'][str(self.product.id)]['quantity'], 1)

        # 5. If admin switches product to Pre-Order mode (allow_preorder=True), ordering 3 jars IS allowed
        self.product.allow_preorder = True
        self.product.save()
        res_preorder = self.client.post(
            reverse('store:cart_add', args=[self.product.id]),
            {'quantity': 2},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(res_preorder.status_code, 200)
        self.assertEqual(res_preorder.json()['cart_total_items'], 3)

    def test_dynamic_bkash_number_in_security_settings_updates_checkout_and_order_success(self):
        """Updating bKash number & account type in Site & Security Settings updates checkout & order confirmation."""
        from dashboard.models import DashboardSecurityConfig
        from store.models import Order

        res_save = self.client.post(reverse('dashboard:security_settings'), {
            'bkash_number': '01911223344',
            'bkash_account_type': 'Merchant',
            'order_duplicate_cooldown_minutes': '5',
            'order_max_active_pending_per_phone': '2',
            'order_cod_cancel_block_threshold': '2',
            'order_rate_limit_per_phone_hourly': '3',
            'order_rate_limit_per_ip_hourly': '5',
            'review_rate_limit_per_ip_hourly': '3',
        })
        self.assertEqual(res_save.status_code, 302)

        cfg = DashboardSecurityConfig.get_config()
        self.assertEqual(cfg.bkash_number, '01911223344')
        self.assertEqual(cfg.bkash_account_type, 'Merchant')

        self.client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 1})
        checkout_res = self.client.get(reverse('store:checkout'))
        self.assertContains(checkout_res, '01911223344')
        self.assertContains(checkout_res, 'Pickpickles bKash Merchant Number')

        order = Order.objects.create(
            customer_name='bKash Buyer',
            customer_phone='01711223399',
            delivery_address='Banani',
            delivery_city='Dhaka',
            delivery_zone='INSIDE_DHAKA',
            payment_method='BKASH',
            payment_status='PENDING_VERIFICATION',
            subtotal=Decimal('450.00'),
            delivery_fee=Decimal('80.00'),
            total_amount=Decimal('530.00'),
        )
        sess = self.client.session
        sess['last_placed_order_number'] = order.order_number
        sess.save()
        success_res = self.client.get(reverse('store:order_success', args=[order.order_number]))
        self.assertContains(success_res, '01911223344')
        self.assertContains(success_res, 'Merchant')







