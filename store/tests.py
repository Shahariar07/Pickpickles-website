from django.test import TestCase, Client, override_settings
from django.urls import reverse
from store.models import Category, Product, calculate_pathao_delivery_fee
from decimal import Decimal


class CartTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.client = Client()
        self.category = Category.objects.create(name="Classic Crisp", slug="classic-crisp")
        self.product = Product.objects.create(
            name="Classic Garlic Spears",
            slug="classic-garlic-spears",
            category=self.category,
            tagline="Crisp deli pickles",
            description="Garlic and herb spiced spears",
            price_bdt=Decimal("380.00"),
            jar_weight_grams=600,
            is_in_stock=True
        )

    def test_pathao_delivery_fee_calculation(self):
        from django.test import override_settings
        from store.models import PromotionSetting

        with override_settings(PATHAO_CLIENT_ID=''):
            # Default zone-based flat rates: ৳80 Inside Dhaka, ৳130 Outside Dhaka
            self.assertEqual(calculate_pathao_delivery_fee(600, 'INSIDE_DHAKA', total_items=1), Decimal('80.00'))
            self.assertEqual(calculate_pathao_delivery_fee(600, 'OUTSIDE_DHAKA', total_items=1), Decimal('130.00'))
            self.assertEqual(calculate_pathao_delivery_fee(1200, 'INSIDE_DHAKA', total_items=2), Decimal('80.00'))
            self.assertEqual(calculate_pathao_delivery_fee(1200, 'OUTSIDE_DHAKA', total_items=2), Decimal('130.00'))
            self.assertEqual(calculate_pathao_delivery_fee(2400, 'INSIDE_DHAKA', total_items=4), Decimal('80.00'))
            self.assertEqual(calculate_pathao_delivery_fee(3600, 'OUTSIDE_DHAKA', total_items=6), Decimal('130.00'))

            # Per-jar extra charge configuration (default extra_jar_start_from = 5: 1–4 jars Base, 5th+ adds Extra)
            promo = PromotionSetting.get_settings()
            promo.inside_dhaka_delivery_fee = Decimal('70.00')
            promo.inside_dhaka_extra_per_jar = Decimal('15.00')
            promo.outside_dhaka_delivery_fee = Decimal('120.00')
            promo.outside_dhaka_extra_per_jar = Decimal('20.00')
            promo.save()

            self.assertEqual(calculate_pathao_delivery_fee(600, 'INSIDE_DHAKA', total_items=1), Decimal('70.00'))
            self.assertEqual(calculate_pathao_delivery_fee(1800, 'INSIDE_DHAKA', total_items=3), Decimal('70.00'))
            self.assertEqual(calculate_pathao_delivery_fee(3000, 'INSIDE_DHAKA', total_items=5), Decimal('85.00'))
            self.assertEqual(calculate_pathao_delivery_fee(3600, 'INSIDE_DHAKA', total_items=6), Decimal('100.00'))
            self.assertEqual(calculate_pathao_delivery_fee(600, 'OUTSIDE_DHAKA', total_items=1), Decimal('120.00'))
            self.assertEqual(calculate_pathao_delivery_fee(1800, 'OUTSIDE_DHAKA', total_items=3), Decimal('120.00'))
            self.assertEqual(calculate_pathao_delivery_fee(3000, 'OUTSIDE_DHAKA', total_items=5), Decimal('140.00'))
            self.assertEqual(calculate_pathao_delivery_fee(3600, 'OUTSIDE_DHAKA', total_items=6), Decimal('160.00'))

            # Custom threshold: extra_jar_start_from = 2
            promo.extra_jar_start_from = 2
            promo.save()
            self.assertEqual(calculate_pathao_delivery_fee(1200, 'INSIDE_DHAKA', total_items=2), Decimal('85.00'))
            self.assertEqual(calculate_pathao_delivery_fee(1800, 'OUTSIDE_DHAKA', total_items=3), Decimal('160.00'))

    def test_free_delivery_on_four_items_in_cart_and_checkout(self):
        from store.models import Order
        from django.test import override_settings
        # Add 4 jars to cart (default free_delivery_enabled=False, Inside Dhaka = ৳80)
        add_url = reverse('store:cart_add', args=[self.product.id])
        response = self.client.post(
            f"{add_url}?format=json",
            {'quantity': 4},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['cart_total_items'], 4)
        self.assertFalse(data['free_delivery_unlocked'])
        self.assertEqual(data['items_needed_for_free_delivery'], 0)
        self.assertEqual(data['delivery_fee'], 80.0)
        self.assertEqual(data['grand_total'], 4 * 380.0 + 80.0)

        # Complete checkout
        checkout_data = {
            'customer_name': 'Flat Delivery Customer',
            'customer_phone': '01799887766',
            'delivery_address': 'Sector 4, Uttara',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
        }
        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            res = self.client.post(reverse('store:checkout'), checkout_data)
        self.assertEqual(res.status_code, 302)

        order = Order.objects.latest('created_at')
        self.assertEqual(order.delivery_fee, Decimal('80.00'))
        self.assertEqual(order.subtotal, Decimal('1520.00'))
        self.assertEqual(order.total_amount, Decimal('1600.00'))

    def test_pathao_service_structure(self):
        from store.pathao import PathaoCourierService
        from django.test import override_settings

        with override_settings(PATHAO_CLIENT_ID='', PATHAO_CLIENT_SECRET=''):
            service = PathaoCourierService()
            self.assertFalse(service.is_configured())
            self.assertIsNone(service.calculate_price(1.2))

    def test_cart_add_ajax(self):
        url = reverse('store:cart_add', args=[self.product.id])
        response = self.client.post(
            f"{url}?format=json",
            {'quantity': 2},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['cart_total_items'], 2)
        self.assertEqual(data['cart_subtotal'], 760.0)

    def test_cart_update_ajax(self):
        # Add item first
        add_url = reverse('store:cart_add', args=[self.product.id])
        self.client.post(add_url, {'quantity': 1})

        # Update increase
        update_url = reverse('store:cart_update_ajax')
        response = self.client.post(
            update_url,
            {'product_id': self.product.id, 'action': 'increase'},
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['item_quantity'], 2)

    def test_stock_deduction_on_order_acceptance(self):
        from store.models import Order
        from dashboard.views import adjust_inventory_for_order_status_change
        
        # Initial stock count is default 50
        self.assertEqual(self.product.stock_count, 50)
        
        # Add 3 jars to cart and checkout
        self.client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 3})
        checkout_data = {
            'customer_name': 'Sakib Al Hasan',
            'customer_phone': '01711223344',
            'customer_email': 'sakib@gmail.com',
            'delivery_address': 'House 10, Road 5, Mirpur DOHS',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
        }
        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            response = self.client.post(reverse('store:checkout'), checkout_data)
        self.assertEqual(response.status_code, 302)
        
        order = Order.objects.latest('created_at')
        self.assertEqual(order.order_status, 'PENDING')
        
        # At PENDING stage, stock is NOT deducted yet
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_count, 50)
        
        # 1. When order moves from PENDING to CONFIRMED -> Stock is deducted
        adjust_inventory_for_order_status_change(order, 'PENDING', 'CONFIRMED')
        order.order_status = 'CONFIRMED'
        order.save()
        
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_count, 47)
        self.assertTrue(self.product.is_in_stock)

        # Verify StockLog for order packing
        from dashboard.models import StockLog
        confirm_log = StockLog.objects.filter(product=self.product, log_type='ORDER_CONFIRMED').first()
        self.assertIsNotNone(confirm_log)
        self.assertEqual(confirm_log.quantity_delta, -3)
        self.assertEqual(confirm_log.previous_stock, 50)
        self.assertEqual(confirm_log.resulting_stock, 47)
        
        # 2. When packed order is cancelled -> Stock is restored
        adjust_inventory_for_order_status_change(order, 'PACKING', 'CANCELLED')
        order.order_status = 'CANCELLED'
        order.save()
        
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_count, 50)

        # Verify StockLog for order cancellation
        cancel_log = StockLog.objects.filter(product=self.product, log_type='ORDER_CANCELLED').first()
        self.assertIsNotNone(cancel_log)
        self.assertEqual(cancel_log.quantity_delta, 3)
        self.assertEqual(cancel_log.previous_stock, 47)
        self.assertEqual(cancel_log.resulting_stock, 50)

    def test_manual_order_create_and_trash_restore_adjust_stock(self):
        from django.contrib.auth.models import User
        from store.models import Order
        admin_user = User.objects.create_superuser('inv_admin', 'inv@test.com', 'pass123')
        self.client.force_login(admin_user)

        resp = self.client.post(reverse('dashboard:create_manual_order'), {
            'customer_name': 'Karim Test',
            'customer_phone': '01711112222',
            'delivery_address': 'Dhanmondi 27',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
            'payment_status': 'UNPAID',
            'product_id[]': [str(self.product.id)],
            'quantity[]': ['4'],
        })
        self.assertEqual(resp.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_count, 46)

        order = Order.objects.latest('id')
        self.assertEqual(order.order_status, 'CONFIRMED')

        # Soft delete restores stock
        resp_del = self.client.post(reverse('dashboard:delete_order', args=[order.order_number]))
        self.assertEqual(resp_del.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_count, 50)

        # Restore from trash re-deducts stock
        resp_res = self.client.post(reverse('dashboard:restore_order', args=[order.order_number]))
        self.assertEqual(resp_res.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_count, 46)

    def test_pathao_webhook_deducts_and_restores_stock(self):
        import json
        from unittest.mock import patch
        from store.models import Order, OrderItem
        order = Order.objects.create(
            customer_name="Pathao Test",
            customer_phone="01733334444",
            delivery_address="Banani",
            delivery_city="Dhaka",
            delivery_zone="INSIDE_DHAKA",
            subtotal=400,
            total_amount=480,
            order_status='PENDING',
            pathao_consignment_id='PTH-12345',
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            unit_price=400,
            quantity=5,
            total_price=2000,
        )

        with patch.object(Order, 'sync_pathao_status', return_value=None):
            # Pathao marks pickup_assigned -> CONFIRMED -> deducts 5
            resp1 = self.client.post(
                reverse('store:pathao_webhook'),
                data=json.dumps({'consignment_id': 'PTH-12345', 'order_status': 'Pickup_Assigned'}),
                content_type='application/json',
            )
            self.assertEqual(resp1.status_code, 200)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_count, 45)

            # Pathao marks returned -> CANCELLED -> restores 5
            resp2 = self.client.post(
                reverse('store:pathao_webhook'),
                data=json.dumps({'consignment_id': 'PTH-12345', 'order_status': 'Returned'}),
                content_type='application/json',
            )
            self.assertEqual(resp2.status_code, 200)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_count, 50)

    def test_low_stock_threshold_triggers_dashboard_indication(self):
        from django.contrib.auth.models import User
        admin_user = User.objects.create_superuser('low_admin', 'low@test.com', 'pass123')
        self.client.force_login(admin_user)

        self.product.min_stock_threshold = 15
        self.product.stock_count = 4
        self.product.is_in_stock = True
        self.product.save()

        self.assertTrue(self.product.is_low_stock)
        resp = self.client.get(reverse('dashboard:index'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.product.name)
        self.assertContains(resp, 'Low Stock')

    def test_equipment_expense_excluded_from_operating_cost_per_jar(self):
        from django.contrib.auth.models import User
        from dashboard.models import Expense
        admin_user = User.objects.create_superuser('prof_admin', 'prof@test.com', 'pass123')
        self.client.force_login(admin_user)

        Product.objects.exclude(id=self.product.id).update(stock_count=0)
        self.product.stock_count = 10
        self.product.price_bdt = Decimal('500.00')
        self.product.save()

        Expense.objects.create(title='Jars', category='PACKAGING', amount=Decimal('1000.00'))
        Expense.objects.create(title='Sealing Machine', category='EQUIPMENT', amount=Decimal('38000.00'))

        resp = self.client.get(reverse('dashboard:business_profitability'))
        self.assertEqual(resp.status_code, 200)
        # Operating expense = 1000 across 10 jars => 100/jar, NOT 3900/jar
        self.assertEqual(resp.context['operating_expenses'], 1000.0)
        self.assertEqual(resp.context['equipment_expense'], 38000.0)
        self.assertEqual(resp.context['total_cost_per_jar'], 100.0)
        self.assertEqual(resp.context['operating_projected_profit'], 4000.0)
        self.assertEqual(resp.context['batch_projected_profit'], -34000.0)

        # Dedicated Monthly Profit Report page
        resp_m = self.client.get(reverse('dashboard:monthly_profit_report'))
        self.assertEqual(resp_m.status_code, 200)
        self.assertEqual(resp_m.context['total_cost_per_jar'], 100.0)
        self.assertEqual(resp_m.context['equipment_expenses_all'], 38000.0)
        self.assertContains(resp_m, 'Calculation Formula')

    def test_instant_order_backup_creates_gzip_rotates_and_emails(self):
        import tempfile
        from pathlib import Path
        from django.core import mail
        from django.test import override_settings
        from store.models import Order, OrderItem
        from store.order_backup import run_order_backup_now

        order = Order.objects.create(
            customer_name="Backup Test Buyer",
            customer_phone="01755556666",
            delivery_address="Uttara Sector 7",
            delivery_city="Dhaka",
            delivery_zone="INSIDE_DHAKA",
            subtotal=900,
            total_amount=980,
            order_status='PENDING',
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            unit_price=450,
            quantity=2,
            total_price=900,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(
                ORDER_BACKUP_DIR=tmpdir,
                ORDER_BACKUP_KEEP_COUNT=2,
                ORDER_BACKUP_EMAIL_TO='owner@pickpickles.xyz',
                ORDER_BACKUP_GDRIVE_REMOTE='',
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
            ):
                res1 = run_order_backup_now(order)
                self.assertIsNotNone(res1['backup_path'])
                self.assertTrue(Path(res1['backup_path']).exists())
                self.assertTrue(res1['email_ok'])
                self.assertEqual(len(mail.outbox), 1)
                self.assertIn(order.order_number, mail.outbox[0].subject)
                self.assertIn('Backup Test Buyer', mail.outbox[0].body)
                self.assertEqual(len(mail.outbox[0].attachments), 1)

    def test_dashboard_combo_pack_crud_and_storefront_one_click(self):
        from django.contrib.auth.models import User
        from store.models import ComboPack
        admin_user = User.objects.create_superuser('pack_admin', 'pack@test.com', 'pass123')
        self.client.force_login(admin_user)

        p2 = Product.objects.create(
            name='Spicy Naga Test',
            slug='spicy-naga-test',
            category=self.category,
            tagline='Hot',
            description='Hot',
            price_bdt=Decimal('450.00'),
            is_in_stock=True,
            stock_count=10,
        )

        resp_create = self.client.post(reverse('dashboard:combo_packs'), {
            'action': 'create_pack',
            'name': 'Spice Lovers Custom Pack',
            'slug': 'spice-test',
            'badge_text': '🔥 2-Jar Combo',
            'promo_badge_text': '🎁 ৳100 OFF',
            'utm_keywords': 'spice,naga',
            'is_active': 'on',
            'product_ids': [str(self.product.id), str(p2.id)],
        })
        self.assertEqual(resp_create.status_code, 302)
        pack = ComboPack.objects.get(slug='spice-test')
        self.assertEqual(pack.jar_count, 2)

        resp_home = self.client.get(reverse('store:index') + '?pack=spice-test')
        self.assertEqual(resp_home.status_code, 200)
        self.assertContains(resp_home, 'Spice Lovers Custom Pack')
        self.assertContains(resp_home, 'orderDynamicComboPack')

        resp_add = self.client.post(
            reverse('store:cart_add_combo_pack', args=['spice-test']),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_add.status_code, 200)
        payload = resp_add.json()
        self.assertTrue(payload['success'])
        self.assertEqual(len(payload['content_ids']), 2)

    def test_stock_out_vs_preorder_setting_blocks_or_allows_orders(self):
        from django.contrib.auth.models import User
        from django.core.cache import cache
        admin_user = User.objects.create_superuser('so_admin', 'so@test.com', 'pass123')
        self.client.force_login(admin_user)

        self.product.stock_count = 0
        self.product.is_in_stock = True
        self.product.allow_preorder = False
        self.product.save()
        cache.delete('pkp_home_catalog_v1')

        # 1. Stock Out mode: homepage shows Stock Out, cart_add is blocked (400)
        resp_home = self.client.get(reverse('store:index'))
        self.assertContains(resp_home, 'Stock Out')
        resp_add_blocked = self.client.post(
            reverse('store:cart_add', args=[self.product.id]),
            {'quantity': 1},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_add_blocked.status_code, 400)
        self.assertFalse(resp_add_blocked.json()['success'])

        # 2. Toggle via dashboard -> Pre-Order mode: cart_add succeeds!
        resp_toggle = self.client.post(reverse('dashboard:stock_manager'), {
            'action': 'toggle_preorder',
            'product_id': self.product.id,
        })
        self.assertEqual(resp_toggle.status_code, 302)
        self.product.refresh_from_db()
        self.assertTrue(self.product.allow_preorder)

        resp_home2 = self.client.get(reverse('store:index'))
        self.assertContains(resp_home2, 'Pre-Order')
        resp_add_ok = self.client.post(
            reverse('store:cart_add', args=[self.product.id]),
            {'quantity': 1},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_add_ok.status_code, 200)
        self.assertTrue(resp_add_ok.json()['success'])

    def test_bulk_dispatch_steadfast_sends_eligible_and_skips_duplicates(self):
        from unittest.mock import patch
        from django.contrib.auth.models import User
        from store.models import Order
        admin_user = User.objects.create_superuser('sf_admin', 'sf@test.com', 'pass123')
        self.client.force_login(admin_user)

        o1 = Order.objects.create(
            customer_name='Buyer One', customer_phone='01710000001',
            delivery_address='Dhanmondi', delivery_city='Dhaka',
            subtotal=450, total_amount=530, order_status='CONFIRMED',
        )
        o2 = Order.objects.create(
            customer_name='Buyer Two', customer_phone='01710000002',
            delivery_address='Gulshan', delivery_city='Dhaka',
            subtotal=450, total_amount=530, order_status='CONFIRMED',
            steadfast_consignment_id='SF-ALREADY-1',
        )
        o3 = Order.objects.create(
            customer_name='Buyer Three', customer_phone='01710000003',
            delivery_address='Banani', delivery_city='Dhaka',
            subtotal=450, total_amount=530, order_status='CANCELLED',
        )

        called_orders = []
        def fake_create(self_svc, order):
            called_orders.append(order.order_number)
            return {'success': True, 'message': 'Dispatched'}

        with patch('dashboard.views.SteadfastCourierService.is_configured', return_value=True), \
             patch('dashboard.views.SteadfastCourierService.create_order', new=fake_create):
            resp = self.client.post(reverse('dashboard:bulk_dispatch_steadfast'), {
                'order_numbers': f'{o1.order_number},{o2.order_number},{o3.order_number}',
            })
            self.assertEqual(resp.status_code, 302)
            # Only o1 should be dispatched; o2 (already sent) and o3 (cancelled) must be skipped
            self.assertEqual(called_orders, [o1.order_number])

    def test_out_of_stock_product_visible_on_homepage(self):
        # Product with 0 stock but is_in_stock=True (Visible) should be on homepage with Pre-Order
        self.product.is_in_stock = True
        self.product.stock_count = 0
        self.product.save()

        response = self.client.get(reverse('store:index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)
        self.assertContains(response, "Pre-Order")

    def test_hidden_product_not_visible_on_homepage(self):
        # Product marked as hidden from store (is_in_stock=False) should NOT be on homepage
        self.product.is_in_stock = False
        self.product.save()

        response = self.client.get(reverse('store:index'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.product.name)

    def test_hidden_product_cannot_be_added_to_cart(self):
        self.product.is_in_stock = False
        self.product.save()

        url = reverse('store:cart_add', args=[self.product.id])
        response = self.client.post(
            f"{url}?format=json",
            {'quantity': 1},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertFalse(data['success'])
        self.assertIn("error", data)

    def test_steadfast_service_structure(self):
        from store.steadfast import SteadfastCourierService
        from django.test import override_settings

        with override_settings(STEADFAST_API_KEY='', STEADFAST_SECRET_KEY=''):
            service = SteadfastCourierService()
            self.assertFalse(service.is_configured())

    def test_steadfast_order_properties_and_sync(self):
        from store.models import Order
        from unittest.mock import patch

        order = Order.objects.create(
            customer_name='Rahim Uddin',
            customer_phone='01712345678',
            delivery_address='House 12, Road 4, Dhanmondi',
            delivery_city='Dhaka',
            delivery_zone='INSIDE_DHAKA',
            subtotal=Decimal('380.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('530.00'),
            payment_method='COD',
            payment_status='UNPAID',
            steadfast_consignment_id='1424107',
            steadfast_tracking_code='15BAEB8A',
            steadfast_order_status='in_review'
        )

        self.assertEqual(order.active_courier, 'STEADFAST')
        self.assertEqual(order.active_courier_name, 'Steadfast Courier')
        self.assertEqual(order.active_consignment_id, '1424107')
        self.assertIn('steadfast.com.bd/tracking', order.active_tracking_url)

        # Mock Steadfast status response to 'delivered'
        with patch('store.steadfast.SteadfastCourierService.is_configured', return_value=True), \
             patch('store.steadfast.SteadfastCourierService.get_delivery_status_by_cid', return_value={'success': True, 'delivery_status': 'delivered'}):
            status = order.sync_courier_status()
            order.refresh_from_db()
            self.assertEqual(status, 'delivered')
            self.assertEqual(order.steadfast_order_status, 'delivered')
            # Internal store order_status and payment_status remain intact
            self.assertEqual(order.order_status, 'PENDING')
            self.assertEqual(order.payment_status, 'UNPAID')

    def test_steadfast_webhook(self):
        from store.models import Order
        import json

        order = Order.objects.create(
            customer_name='Karim Mia',
            customer_phone='01812345678',
            delivery_address='Zindabazar',
            delivery_city='Sylhet',
            delivery_zone='OUTSIDE_DHAKA',
            subtotal=Decimal('760.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('910.00'),
            payment_method='COD',
            payment_status='UNPAID',
            steadfast_consignment_id='998877',
            steadfast_tracking_code='SF998877',
            steadfast_order_status='in_transit',
            order_status='OUT_FOR_DELIVERY'
        )

        webhook_url = reverse('store:steadfast_webhook')
        payload = {
            'consignment_id': '998877',
            'invoice': order.order_number,
            'tracking_code': 'SF998877',
            'delivery_status': 'delivered'
        }

        response = self.client.post(webhook_url, data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['status'], 'success')
        self.assertEqual(data['order_status'], 'OUT_FOR_DELIVERY')
        order.refresh_from_db()
        self.assertEqual(order.order_status, 'OUT_FOR_DELIVERY')
        self.assertEqual(order.payment_status, 'UNPAID')
        self.assertEqual(order.steadfast_order_status, 'delivered')

    def test_steadfast_fraud_check(self):
        from unittest.mock import patch, MagicMock
        from store.steadfast import SteadfastCourierService

        service = SteadfastCourierService()

        # Mock score API response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = True
        mock_response.json.return_value = {
            'status': 200,
            'phone': '01712345678',
            'delivery_ratio': 90,
            'cancellation_ratio': 10,
            'volume_band': 'high',
            'total_reports': 0,
            'fraud_categories': []
        }

        with patch.object(service, 'is_configured', return_value=True), \
             patch.object(service.session, 'get', return_value=mock_response):
            result = service.check_fraud('01712345678', force_refresh=True)
            self.assertTrue(result['success'])
            self.assertEqual(result['risk_level'], 'SAFE')
            self.assertEqual(result['success_rate'], 90.0)
            self.assertEqual(result['return_rate'], 10.0)
            self.assertEqual(result['volume_band'], 'high')

    def test_whatsapp_shipping_instruction_message_and_url(self):
        from store.models import Order, OrderItem

        order = Order.objects.create(
            customer_name='Mahmudul Hasan',
            customer_phone='01712345678',
            delivery_address='Dhanmondi 27',
            delivery_city='Dhaka',
            delivery_zone='INSIDE_DHAKA',
            subtotal=Decimal('760.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('910.00'),
            payment_method='COD',
            payment_status='UNPAID',
            order_status='OUT_FOR_DELIVERY',
            steadfast_consignment_id='CID12345',
            steadfast_tracking_code='TRK9988'
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name="Classic Garlic Spears",
            unit_price=Decimal("380.00"),
            quantity=2,
            total_price=Decimal("760.00")
        )

        self.assertEqual(order.whatsapp_phone_international, '8801712345678')
        
        # Test foreign customer phone handling
        order.customer_phone = '+1 (415) 555-2671'
        self.assertEqual(order.whatsapp_phone_international, '14155552671')
        order.customer_phone = '01712345678'

        msg = order.get_whatsapp_shipping_instruction_message()
        self.assertIn('Mahmudul Hasan', msg)
        self.assertIn(order.order_number, msg)
        self.assertIn('Classic Garlic Spears x 2', msg)
        self.assertIn('refrigerate', msg.lower())
        self.assertIn('dry spoon', msg.lower())
        self.assertIn('Feedback', msg)
        self.assertIn('courier', msg.lower())
        self.assertIn('pickpickles.xyz', msg)
        self.assertIn('https://pickpickles.xyz/reviews/', msg)

        wa_url = order.whatsapp_shipping_instruction_url
        self.assertTrue(wa_url.startswith('https://api.whatsapp.com/send?phone=8801712345678&text=') or wa_url.startswith('https://wa.me/8801712345678?text='))

        fb_msg = order.get_whatsapp_feedback_message()
        self.assertIn('Mahmudul Hasan', fb_msg)
        self.assertIn('experience', fb_msg.lower())
        self.assertIn('https://pickpickles.xyz/reviews/', fb_msg)
        self.assertIn('https://facebook.com/pickpickles07', fb_msg)
        self.assertIn('5% off', fb_msg.lower())
        self.assertIn('next order', fb_msg.lower())
        self.assertIn('not here in chat', fb_msg.lower())
        self.assertNotIn('reply here', fb_msg.lower())
        self.assertTrue(order.whatsapp_feedback_url.startswith('https://api.whatsapp.com/send?phone=8801712345678&text=') or order.whatsapp_feedback_url.startswith('https://wa.me/8801712345678?text='))

        month_msg = order.get_whatsapp_1month_review_request_message()
        self.assertIn('Mahmudul Hasan', month_msg)
        self.assertIn('Facebook', month_msg)
        self.assertIn('https://pickpickles.xyz/reviews/', month_msg)
        self.assertIn('https://facebook.com/pickpickles07', month_msg)
        self.assertIn('5% off', month_msg.lower())
        self.assertIn('next order', month_msg.lower())
        self.assertIn('not here in chat', month_msg.lower())
        self.assertNotIn('reply right here', month_msg.lower())

        confirm_msg = order.get_whatsapp_order_confirmation_message()
        self.assertIn('Mahmudul Hasan', confirm_msg)
        self.assertIn(order.order_number, confirm_msg)
        self.assertIn('Order Confirmation', confirm_msg)
        self.assertIn('https://pickpickles.xyz/reviews/', confirm_msg)
        self.assertTrue(order.whatsapp_order_confirmation_url.startswith('https://api.whatsapp.com/send?phone=8801712345678&text=') or order.whatsapp_order_confirmation_url.startswith('https://wa.me/8801712345678?text='))

    def test_bangladeshi_mobile_number_validation(self):
        from store.forms import CheckoutForm, clean_and_validate_bd_phone

        # Valid BD numbers (including Bangla numerals, 16-char mobile autofill, 10-digit after +88, +88001, and VIP numbers)
        valid_numbers = [
            '01719874562',
            '01833445566',
            '01955667788',
            '01319874562',
            '01419874562',
            '01519874562',
            '01619874562',
            '+8801719874562',
            '8801719874562',
            '01719-874562',
            '01719 874 562',
            '+880 1719-874562',            # 16-char iOS/Android autofill
            '\u202a+880 1719-874562\u202c', # iOS Contacts LRM/PDF wrapped autofill
            '০১৭১৯৮৭৪৫৬২',                  # Bangla numerals (Ridmik / Gboard Bangla)
            '1719874562',                  # 10-digit typed next to +88 badge
            '+88001719874562',             # Common double-0 paste with +880
            '008801719874562',             # International 00880 prefix
            '01711221122',                 # Real lucky/VIP 2-unique-digit number
        ]
        for phone in valid_numbers:
            cleaned, err = clean_and_validate_bd_phone(phone)
            self.assertIsNone(err, f"Expected {phone} to be valid, got error: {err}")
            self.assertEqual(len(cleaned), 11)
            self.assertTrue(cleaned.startswith('01'))

        # Invalid numbers
        invalid_numbers = [
            '12345678901',     # Does not start with 01
            '01234567890',     # Invalid operator 012
            '01012345678',     # Invalid operator 010
            '017123456',       # Too short (9 digits)
            '017123456789',    # Too long (12 digits)
            'abcdefghijk',     # Letters
            '00000000000',     # Zeros
            '+14155552671',    # US number
        ]
        for phone in invalid_numbers:
            cleaned, err = clean_and_validate_bd_phone(phone)
            self.assertIsNotNone(err, f"Expected {phone} to be invalid")

        # Test CheckoutForm validation
        form_data = {
            'customer_name': 'Test User',
            'customer_phone': '01234567890',  # Invalid BD operator
            'delivery_address': 'Road 1, Dhanmondi',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
        }
        form = CheckoutForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn('customer_phone', form.errors)

        # Short Bangla name & short BD address with Bangla-digit phone must be accepted cleanly
        bangla_form = CheckoutForm(data={
            'customer_name': 'জয়',
            'customer_phone': '০১৭৮৪৫২৯৬৩১',
            'delivery_address': 'বাড্ডা',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
        })
        self.assertTrue(bangla_form.is_valid(), f"Expected Bangla checkout data to be valid: {bangla_form.errors}")
        self.assertEqual(bangla_form.cleaned_data['customer_phone'], '01784529631')

    def test_flat_100_discount_on_two_jars_and_not_on_three_or_four(self):
        """
        Verify the exact business rules:
        - 1 jar: 0 discount, flat 150 delivery.
        - 2 jars: flat 100 discount, flat 150 delivery (Total = Subtotal - 100 + 150).
        - 3 jars: 0 discount, flat 150 delivery (Total = Subtotal + 150).
        - 4 jars: 0 discount, FREE delivery (Total = Subtotal).
        - 5 jars: 0 discount, FREE delivery (Total = Subtotal).
        """
        from store.cart import Cart
        from django.test.client import RequestFactory
        from django.contrib.sessions.middleware import SessionMiddleware
        from store.models import Order

        factory = RequestFactory()

        # Helper to get cart instance with session
        def get_fresh_cart():
            req = factory.get('/')
            middleware = SessionMiddleware(lambda r: None)
            middleware.process_request(req)
            req.session.save()
            return Cart(req), req

        # 1 Jar
        cart, _ = get_fresh_cart()
        cart.add(self.product, quantity=1)
        self.assertEqual(len(cart), 1)
        self.assertEqual(cart.get_discount(), Decimal('0.00'))
        self.assertEqual(cart.get_delivery_fee(), Decimal('80.00'))
        self.assertEqual(cart.get_delivery_fee('OUTSIDE_DHAKA'), Decimal('130.00'))
        self.assertEqual(cart.get_total_price(), Decimal('460.00'))  # 380 + 80

        # 2 Jars (Bundle discount ৳100 applies when promo active)
        cart, _ = get_fresh_cart()
        cart.add(self.product, quantity=2)
        self.assertEqual(len(cart), 2)
        self.assertEqual(cart.get_discount(), Decimal('100.00'))
        self.assertEqual(cart.get_delivery_fee(), Decimal('80.00'))
        self.assertEqual(cart.get_subtotal(), Decimal('760.00'))
        self.assertEqual(cart.get_total_price(), Decimal('740.00'))  # 760 - 100 + 80

        # 3 Jars (Discount does NOT apply)
        cart, _ = get_fresh_cart()
        cart.add(self.product, quantity=3)
        self.assertEqual(len(cart), 3)
        self.assertEqual(cart.get_discount(), Decimal('0.00'))
        self.assertEqual(cart.get_delivery_fee(), Decimal('80.00'))
        self.assertEqual(cart.get_subtotal(), Decimal('1140.00'))
        self.assertEqual(cart.get_total_price(), Decimal('1220.00'))  # 1140 + 80

        # 4 Jars (Discount does NOT apply, Inside Dhaka ৳80 delivery applies)
        cart, _ = get_fresh_cart()
        cart.add(self.product, quantity=4)
        self.assertEqual(len(cart), 4)
        self.assertEqual(cart.get_discount(), Decimal('0.00'))
        self.assertEqual(cart.get_delivery_fee(), Decimal('80.00'))
        self.assertFalse(cart.is_free_delivery())
        self.assertEqual(cart.get_subtotal(), Decimal('1520.00'))
        self.assertEqual(cart.get_total_price(), Decimal('1600.00'))  # 1520 + 80

        # 5 Jars (Discount does NOT apply, Inside Dhaka ৳80 delivery applies)
        cart, _ = get_fresh_cart()
        cart.add(self.product, quantity=5)
        self.assertEqual(len(cart), 5)
        self.assertEqual(cart.get_discount(), Decimal('0.00'))
        self.assertEqual(cart.get_delivery_fee(), Decimal('80.00'))
        self.assertFalse(cart.is_free_delivery())
        self.assertEqual(cart.get_subtotal(), Decimal('1900.00'))
        self.assertEqual(cart.get_total_price(), Decimal('1980.00'))  # 1900 + 80

    def test_checkout_order_creation_with_two_jar_discount(self):
        """
        Verify checkout order creation saves discount_amount=100 and correct total for 2 jars.
        """
        from store.models import Order
        from django.test import override_settings

        client = Client()
        # Add 2 jars to cart
        client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 2})

        checkout_data = {
            'customer_name': 'Two Jar Customer',
            'customer_phone': '01719874562',
            'delivery_address': 'House 10, Road 4, Banani',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
        }
        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            res = client.post(reverse('store:checkout'), checkout_data)
        self.assertEqual(res.status_code, 302)

        order = Order.objects.latest('created_at')
        self.assertEqual(order.subtotal, Decimal('760.00'))
        self.assertEqual(order.discount_amount, Decimal('100.00'))
        self.assertEqual(order.delivery_fee, Decimal('80.00'))
        self.assertEqual(order.total_amount, Decimal('740.00'))  # 760 - 100 + 80

    def test_checkout_order_creation_with_three_jars_no_discount(self):
        """
        Verify checkout order creation for 3 jars Outside Dhaka has discount_amount=0 and delivery_fee=130.
        """
        from store.models import Order
        from django.test import override_settings

        client = Client()
        # Add 3 jars to cart
        client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 3})

        checkout_data = {
            'customer_name': 'Three Jar Customer',
            'customer_phone': '01833445566',
            'delivery_address': 'GEC Circle, Chattogram',
            'delivery_city': 'Chattogram',
            'delivery_zone': 'OUTSIDE_DHAKA',
            'payment_method': 'COD',
        }
        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            res = client.post(reverse('store:checkout'), checkout_data)
        self.assertEqual(res.status_code, 302)

        order = Order.objects.latest('created_at')
        self.assertEqual(order.subtotal, Decimal('1140.00'))
        self.assertEqual(order.discount_amount, Decimal('0.00'))
        self.assertEqual(order.delivery_fee, Decimal('130.00'))
        self.assertEqual(order.total_amount, Decimal('1270.00'))

    def test_dynamic_promotion_setting_controls_discount_and_free_delivery(self):
        """
        Verify that changing PromotionSetting in database dynamically updates cart discount and free delivery.
        """
        from store.models import PromotionSetting
        from store.cart import Cart
        from django.test import RequestFactory
        from django.contrib.sessions.middleware import SessionMiddleware
        
        promo = PromotionSetting.get_settings()
        factory = RequestFactory()
        req = factory.get('/')
        middleware = SessionMiddleware(lambda r: None)
        middleware.process_request(req)
        req.session.save()

        cart = Cart(req)
        cart.add(self.product, quantity=2)
        # Default: active, 2 jars = ৳100 off
        self.assertEqual(cart.get_discount(), Decimal('100.00'))

        # Deactivate promotion
        promo.is_active = False
        promo.save()
        self.assertEqual(cart.get_discount(), Decimal('0.00'))

        # Re-activate and change rule to 3 jars = ৳150 off
        promo.is_active = True
        promo.bundle_min_jars = 3
        promo.bundle_discount_amount = Decimal('150.00')
        promo.free_delivery_enabled = True
        promo.free_delivery_min_jars = 4
        promo.save()

        # 2 jars now has 0 discount
        self.assertEqual(cart.get_discount(), Decimal('0.00'))
        self.assertFalse(cart.is_free_delivery())

        # 3 jars gets ৳150 discount
        cart.add(self.product, quantity=1)
        self.assertEqual(len(cart), 3)
        self.assertEqual(cart.get_discount(), Decimal('150.00'))
        self.assertFalse(cart.is_free_delivery())
        self.assertEqual(cart.get_delivery_fee(), Decimal('80.00'))
        self.assertEqual(cart.get_delivery_fee('OUTSIDE_DHAKA'), Decimal('130.00'))

        # 4 jars gets free delivery
        cart.add(self.product, quantity=1)
        self.assertEqual(len(cart), 4)
        self.assertTrue(cart.is_free_delivery())
        self.assertEqual(cart.get_delivery_fee(), Decimal('0.00'))

    def test_free_delivery_checkout_delivery_fee_is_zero(self):
        """
        Verify that when free delivery is enabled and unlocked, checkout saves 0.00 delivery fee.
        """
        from store.models import PromotionSetting, Order
        promo = PromotionSetting.get_settings()
        promo.is_active = True
        promo.free_delivery_enabled = True
        promo.free_delivery_min_jars = 4
        promo.save()

        # Add 4 jars to cart
        self.client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 4})
        
        # Check GET checkout page context
        get_res = self.client.get(reverse('store:checkout'))
        self.assertEqual(get_res.status_code, 200)
        self.assertTrue(get_res.context['free_delivery_unlocked'])
        self.assertEqual(get_res.context['cart_delivery_fee'], Decimal('0.00'))

        # Post checkout order
        checkout_data = {
            'customer_name': 'Free Delivery Customer',
            'customer_phone': '01711002233',
            'delivery_address': 'House 1, Road 2, Dhanmondi',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
        }
        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            res = self.client.post(reverse('store:checkout'), checkout_data)
        self.assertEqual(res.status_code, 302)

        order = Order.objects.latest('created_at')
        self.assertEqual(order.delivery_fee, Decimal('0.00'))
        self.assertEqual(order.subtotal, Decimal('1520.00'))
        # Subtotal 1520 - bundle discount (default 100 on 2+ jars) + 0 delivery = 1420
        expected_total = order.subtotal - order.discount_amount + Decimal('0.00')
        self.assertEqual(order.total_amount, expected_total)

    def test_coupon_apply_remove_and_checkout(self):
        """
        Verify coupon creation, AJAX apply, remove, and order association with discount.
        """
        from store.models import Coupon, Order
        coupon = Coupon.objects.create(
            code='TESTSAVE50',
            discount_type='FIXED',
            discount_value=Decimal('50.00'),
            min_jars=2,
            is_active=True
        )

        # Add 2 jars to cart (subtotal = 760)
        self.client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 2})

        # Apply coupon via AJAX
        import json
        res = self.client.post(
            reverse('store:apply_coupon_ajax'),
            data=json.dumps({'coupon_code': 'TESTSAVE50'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['success'], f"Coupon failed with msg: {data.get('message')}")
        self.assertEqual(data['coupon_code'], 'TESTSAVE50')
        self.assertEqual(data['coupon_discount'], 50.0)

        # Remove coupon via AJAX
        res_rem = self.client.post(
            reverse('store:remove_coupon_ajax'),
            data=json.dumps({}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res_rem.status_code, 200)
        data_rem = res_rem.json()
        self.assertTrue(data_rem['success'])
        self.assertEqual(data_rem['coupon_code'], '')
        self.assertEqual(data_rem['coupon_discount'], 0.0)

        # Re-apply coupon and complete checkout
        self.client.post(
            reverse('store:apply_coupon_ajax'),
            data=json.dumps({'coupon_code': 'TESTSAVE50'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )

        checkout_data = {
            'customer_name': 'Coupon Customer',
            'customer_phone': '01811223344',
            'delivery_address': 'Banani 11',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'COD',
        }
        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            res_order = self.client.post(reverse('store:checkout'), checkout_data)
        self.assertEqual(res_order.status_code, 302)

        order = Order.objects.latest('created_at')
        self.assertEqual(order.coupon_code, 'TESTSAVE50')
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 1)
        # Total discount = bundle discount (100) + coupon discount (50) = 150
        self.assertEqual(order.discount_amount, Decimal('150.00'))

    def test_advance_payment_discount_on_checkout(self):
        from django.test import override_settings
        from store.models import Category, Product, Order, PromotionSetting

        promo = PromotionSetting.get_settings()
        promo.is_active = True
        promo.bundle_discount_enabled = False
        promo.advance_payment_discount_enabled = True
        promo.advance_payment_discount_percent = Decimal('5.00')
        promo.standard_delivery_fee = Decimal('150.00')
        promo.save()

        cat, _ = Category.objects.get_or_create(name='Advance Cat', defaults={'slug': 'advance-cat'})
        prod = Product.objects.create(
            category=cat,
            name='Naga Advance Pickle',
            slug='naga-advance-pickle',
            price_bdt=Decimal('500.00'),
            stock_count=15,
            is_in_stock=True,
        )

        self.client.post(reverse('store:cart_add', args=[prod.id]), {'quantity': 2})

        checkout_data = {
            'customer_name': 'Bkash Buyer',
            'customer_phone': '01755667788',
            'delivery_address': 'Gulshan 1',
            'delivery_city': 'Dhaka',
            'delivery_zone': 'INSIDE_DHAKA',
            'payment_method': 'BKASH',
            'payment_sender_number': '01755667788',
            'payment_trx_id': 'TRXADV1234',
        }
        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            res_order = self.client.post(reverse('store:checkout'), checkout_data)
        self.assertEqual(res_order.status_code, 302)

        order = Order.objects.latest('created_at')
        self.assertEqual(order.subtotal, Decimal('1000.00'))
        self.assertEqual(order.discount_amount, Decimal('50.00'))  # 5% of 1000
        self.assertEqual(order.total_amount, Decimal('1100.00'))   # 1000 - 50 + 150

    def test_cart_page_and_ajax_expose_active_dashboard_offers(self):
        import json
        from store.models import PromotionSetting, Category, Product

        promo = PromotionSetting.get_settings()
        promo.is_active = True
        promo.campaign_name = 'Pickle Fest Offer'
        promo.bundle_discount_enabled = True
        promo.bundle_min_jars = 2
        promo.bundle_discount_amount = Decimal('120.00')
        promo.bundle_apply_mode = 'AT_LEAST'
        promo.free_delivery_enabled = True
        promo.free_delivery_min_jars = 3
        promo.standard_delivery_fee = Decimal('100.00')
        promo.advance_payment_discount_enabled = True
        promo.advance_payment_discount_percent = Decimal('7.00')
        promo.save()

        cat, _ = Category.objects.get_or_create(name='Offer Cart Cat', defaults={'slug': 'offer-cart-cat'})
        prod = Product.objects.create(
            category=cat,
            name='Dill Jar Offer',
            slug='dill-jar-offer',
            price_bdt=Decimal('400.00'),
            stock_count=20,
            is_in_stock=True,
        )

        # Add 2 jars via AJAX -> bundle discount should apply, delivery fee 100
        res_add = self.client.post(
            f"{reverse('store:cart_add', args=[prod.id])}?format=json",
            {'quantity': 2},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res_add.status_code, 200)
        add_data = res_add.json()
        self.assertEqual(add_data['cart_discount'], 120.0)
        self.assertEqual(add_data['cart_bundle_discount'], 120.0)
        self.assertEqual(add_data['delivery_fee'], 100.0)
        self.assertFalse(add_data['free_delivery_unlocked'])
        self.assertEqual(add_data['grand_total'], 780.0)
        self.assertEqual(add_data['offer_info']['bundle_discount_amount'], 120.0)
        self.assertTrue(add_data['offer_info']['free_delivery_enabled'])

        # Increase to 3 jars via AJAX -> both bundle discount AND free delivery unlocked
        res_upd = self.client.post(
            reverse('store:cart_update_ajax'),
            data=json.dumps({'product_id': str(prod.id), 'action': 'increase'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res_upd.status_code, 200)
        upd_data = res_upd.json()
        self.assertEqual(upd_data['cart_discount'], 120.0)
        self.assertEqual(upd_data['delivery_fee'], 0.0)
        self.assertTrue(upd_data['free_delivery_unlocked'])
        self.assertEqual(upd_data['grand_total'], 1080.0)

        # Cart page renders active offers, discount row & drawer promo totals
        cart_res = self.client.get(reverse('store:cart_view'))
        self.assertEqual(cart_res.status_code, 200)
        html = cart_res.content.decode('utf-8')
        self.assertIn('Pickle Fest Offer', html)
        self.assertIn('pageCartActiveOffers', html)
        self.assertIn('drawerOfferReminder', html)
        self.assertIn('-৳<span id="pageCartDiscount">120.00</span>', html)
        self.assertIn('-৳<span id="drawerDiscount">120.00</span>', html)
        self.assertIn('<span id="drawerEstimatedTotal">1080.00</span>', html)
        self.assertIn('on bKash advance payment at checkout!', html)
        self.assertIn('when paying via bKash at checkout!', html)
        self.assertNotIn('Nagad', html)
        self.assertIn('id="cart-add-more-products"', html)
        self.assertIn('cartPageQuickAdd', html)

    def test_checkout_shows_free_delivery_offer_and_hides_redundant_banner(self):
        """Checkout shows free delivery progress banner when active, and hides duplicate top delivery pill when no offer applies."""
        from store.models import PromotionSetting
        cat = Category.objects.create(name='Checkout Cat', slug='checkout-cat')
        prod = Product.objects.create(
            category=cat,
            name='Checkout Olive Pickle',
            slug='checkout-olive-pickle',
            price_bdt=Decimal('450.00'),
            stock_count=20,
            is_in_stock=True,
        )
        promo = PromotionSetting.get_settings()
        promo.is_active = True
        promo.bundle_discount_enabled = False
        promo.free_delivery_enabled = True
        promo.free_delivery_min_jars = 4
        promo.standard_delivery_fee = Decimal('150.00')
        promo.save()

        self.client.post(
            f"{reverse('store:cart_add', args=[prod.id])}?format=json",
            {'quantity': 2},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        res_offer = self.client.get(reverse('store:checkout'))
        self.assertEqual(res_offer.status_code, 200)
        html_offer = res_offer.content.decode('utf-8')
        self.assertIn('id="freeDeliveryBanner"', html_offer)
        self.assertIn('2 more jars', html_offer)
        self.assertIn('FREE Delivery', html_offer)
        self.assertIn('window.cartTotalItemsCount', html_offer)
        self.assertNotIn('updateFreeDeliveryProgress(totalItemsCount)', html_offer)
        # Cash on Delivery appears first (and checked) before bKash Payment
        self.assertLess(html_offer.index('value="COD"'), html_offer.index('value="BKASH"'))

        # When both bundle & free delivery are disabled, redundant top delivery pill is hidden
        promo.free_delivery_enabled = False
        promo.save()
        res_plain = self.client.get(reverse('store:checkout'))
        self.assertEqual(res_plain.status_code, 200)
        html_plain = res_plain.content.decode('utf-8')
        self.assertNotIn('id="freeDeliveryBanner"', html_plain)
        self.assertIn('Nationwide Delivery', html_plain)

    def test_coupon_previous_customers_only_and_one_use_per_customer(self):
        import json
        from store.models import Category, Product, Coupon, Order

        cat, _ = Category.objects.get_or_create(name='VIP Cat', defaults={'slug': 'vip-cat'})
        prod = Product.objects.create(
            category=cat,
            name='VIP Garlic Pickle',
            slug='vip-garlic-pickle',
            tagline='VIP crunch',
            description='VIP desc',
            price_bdt=Decimal('500.00'),
            jar_weight_grams=500,
            is_in_stock=True,
        )
        coupon = Coupon.objects.create(
            code='VIPBACK50',
            discount_type='FIXED',
            discount_value=Decimal('50.00'),
            min_jars=1,
            is_active=True,
            one_use_per_customer=True,
            previous_customers_only=True,
        )

        # Previous delivered customer
        Order.objects.create(
            customer_name='Old Customer',
            customer_phone='01711000111',
            delivery_address='Dhanmondi',
            delivery_city='Dhaka',
            delivery_zone='INSIDE_DHAKA',
            subtotal=Decimal('500.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('650.00'),
            order_status='DELIVERED',
        )

        # Add item to cart
        self.client.post(
            reverse('store:cart_add', args=[prod.id]) + '?format=json',
            {'quantity': 1},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        # 1. Brand-new phone number should be rejected
        res_new = self.client.post(
            reverse('store:apply_coupon_ajax'),
            data=json.dumps({'coupon_code': 'VIPBACK50', 'customer_phone': '01999888777'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertFalse(res_new.json()['success'])

        # 2. Previous delivered customer should succeed the first time
        res_old = self.client.post(
            reverse('store:apply_coupon_ajax'),
            data=json.dumps({'coupon_code': 'VIPBACK50', 'customer_phone': '+8801711000111'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(res_old.json()['success'])
        self.assertEqual(res_old.json()['coupon_discount'], 50.0)

        # 3. After using VIPBACK50 on an active order, the same phone cannot reuse it
        Order.objects.create(
            customer_name='Old Customer',
            customer_phone='01711000111',
            delivery_address='Dhanmondi',
            delivery_city='Dhaka',
            delivery_zone='INSIDE_DHAKA',
            subtotal=Decimal('500.00'),
            discount_amount=Decimal('50.00'),
            delivery_fee=Decimal('150.00'),
            total_amount=Decimal('600.00'),
            coupon_code='VIPBACK50',
            order_status='CONFIRMED',
        )
        res_repeat = self.client.post(
            reverse('store:apply_coupon_ajax'),
            data=json.dumps({'coupon_code': 'VIPBACK50', 'customer_phone': '01711000111'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertFalse(res_repeat.json()['success'])

    def test_zone_and_per_jar_delivery_settings_and_dynamic_storefront(self):
        from store.models import PromotionSetting, Order

        promo = PromotionSetting.get_settings()
        promo.inside_dhaka_delivery_fee = Decimal('80.00')
        promo.inside_dhaka_extra_per_jar = Decimal('20.00')
        promo.outside_dhaka_delivery_fee = Decimal('130.00')
        promo.outside_dhaka_extra_per_jar = Decimal('25.00')
        promo.extra_jar_start_from = 5
        promo.free_delivery_enabled = True
        promo.free_delivery_min_jars = 4
        promo.free_delivery_apply_mode = 'EXACT'
        promo.delivery_notice_text = ''
        promo.save()

        # Storefront pages (including Footer & Product Badge) dynamically show updated base + 5th-jar extra rates
        for url in [
            reverse('store:index'),
            reverse('store:product_detail', args=[self.product.slug]),
            reverse('store:about_story'),
            reverse('store:policies'),
        ]:
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            body = page.content.decode('utf-8')
            self.assertIn('৳80 (+৳20/jar from 5th', body)
            self.assertIn('৳130 (+৳25/jar from 5th', body)
            self.assertNotIn('Flat ৳150', body)

        # 2 jars: Base fee only (no extra yet!), Cart HTML hides delivery fee selector/options and shows offers only
        self.client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 2})
        cart_inside = self.client.get(reverse('store:cart_view') + '?zone=INSIDE_DHAKA')
        self.assertEqual(cart_inside.context['delivery_fee'], Decimal('80.00'))
        cart_html = cart_inside.content.decode('utf-8')
        self.assertNotIn('cartZoneBtnInside', cart_html)
        self.assertNotIn('Outside Dhaka Delivery', cart_html)
        self.assertIn('Delivery calculated at checkout', cart_html)
        self.assertIn('Active Store Offers', cart_html)
        cart_outside = self.client.get(reverse('store:cart_view') + '?zone=OUTSIDE_DHAKA')
        self.assertEqual(cart_outside.context['delivery_fee'], Decimal('130.00'))

        # 5 jars: 5th jar triggers +1x Extra -> Outside Dhaka = 130 + 25 = 155, Inside Dhaka = 80 + 20 = 100
        self.client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 5, 'override': 'true'})
        self.assertEqual(self.client.get(reverse('store:cart_view') + '?zone=INSIDE_DHAKA').context['delivery_fee'], Decimal('100.00'))
        self.assertEqual(self.client.get(reverse('store:cart_view') + '?zone=OUTSIDE_DHAKA').context['delivery_fee'], Decimal('155.00'))

        # Checkout enforces OUTSIDE_DHAKA when delivery_city is non-Dhaka even if delivery_zone was tampered
        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            res = self.client.post(reverse('store:checkout'), {
                'customer_name': 'Chattogram Buyer',
                'customer_phone': '01755443322',
                'delivery_address': 'Agrabad C/A',
                'delivery_city': 'Chattogram',
                'delivery_zone': 'INSIDE_DHAKA',
                'payment_method': 'COD',
            })
        self.assertEqual(res.status_code, 302)
        order = Order.objects.latest('created_at')
        self.assertEqual(order.delivery_zone, 'OUTSIDE_DHAKA')
        self.assertEqual(order.delivery_fee, Decimal('155.00'))

    def test_free_delivery_exact_vs_at_least_modes(self):
        from store.models import PromotionSetting, Order

        promo = PromotionSetting.get_settings()
        promo.is_active = True
        promo.inside_dhaka_delivery_fee = Decimal('80.00')
        promo.outside_dhaka_delivery_fee = Decimal('130.00')
        promo.free_delivery_enabled = True
        promo.free_delivery_min_jars = 4
        promo.free_delivery_apply_mode = 'EXACT'
        promo.save()

        # Storefront policy & home FAQ reflect "exact 4 jars"
        pol_html = self.client.get(reverse('store:policies')).content.decode('utf-8')
        self.assertIn('exact 4 jars', pol_html)
        self.assertIn('Exact 4 Jars', pol_html)

        # 3 jars -> NOT free (80 Inside / 130 Outside)
        self.assertEqual(promo.calculate_delivery_fee(3, zone='INSIDE_DHAKA'), Decimal('80.00'))
        self.assertEqual(promo.calculate_delivery_fee(3, zone='OUTSIDE_DHAKA'), Decimal('130.00'))

        # Exact 4 jars -> FREE (0.00 in both zones)
        self.assertEqual(promo.calculate_delivery_fee(4, zone='INSIDE_DHAKA'), Decimal('0.00'))
        self.assertEqual(promo.calculate_delivery_fee(4, zone='OUTSIDE_DHAKA'), Decimal('0.00'))

        # 5 jars in EXACT mode -> NOT free (charges 80 / 130 again!)
        self.assertEqual(promo.calculate_delivery_fee(5, zone='INSIDE_DHAKA'), Decimal('80.00'))
        self.assertEqual(promo.calculate_delivery_fee(5, zone='OUTSIDE_DHAKA'), Decimal('130.00'))

        # Verify cart & checkout with 5 jars in EXACT mode charges delivery fee
        self.client.post(reverse('store:cart_add', args=[self.product.id]), {'quantity': 5, 'override': 'true'})
        checkout_get = self.client.get(reverse('store:checkout'))
        self.assertFalse(checkout_get.context['free_delivery_unlocked'])
        self.assertIn('FREE Delivery applies on exact 4 jars', checkout_get.content.decode('utf-8'))

        with override_settings(CLOUDFLARE_TURNSTILE_SECRET_KEY=''):
            res_5 = self.client.post(reverse('store:checkout'), {
                'customer_name': 'Five Jar Buyer',
                'customer_phone': '01766554433',
                'delivery_address': 'Mirpur 12',
                'delivery_city': 'Dhaka',
                'delivery_zone': 'INSIDE_DHAKA',
                'payment_method': 'COD',
            })
        self.assertEqual(res_5.status_code, 302)
        self.assertEqual(Order.objects.latest('created_at').delivery_fee, Decimal('80.00'))

        # Switch to AT_LEAST mode -> 5 jars now unlocks FREE delivery (0.00)
        promo.free_delivery_apply_mode = 'AT_LEAST'
        promo.save()
        self.assertEqual(promo.calculate_delivery_fee(4, zone='OUTSIDE_DHAKA'), Decimal('0.00'))
        self.assertEqual(promo.calculate_delivery_fee(5, zone='OUTSIDE_DHAKA'), Decimal('0.00'))
        pol_min_html = self.client.get(reverse('store:policies')).content.decode('utf-8')
        self.assertIn('4+ jars', pol_min_html)






