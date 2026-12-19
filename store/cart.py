import math
from decimal import Decimal
from django.conf import settings
from .models import Product, calculate_pathao_delivery_fee, PromotionSetting, Coupon


class Cart:
    def __init__(self, request):
        self.session = request.session
        cart = self.session.get('pickpickles_cart')
        if not cart:
            cart = self.session['pickpickles_cart'] = {}
        self.cart = cart

    def add(self, product, quantity=1, override_quantity=False, variant=None):
        variant = (variant or '').strip()
        cart_key = f"{product.id}_{variant}" if variant else str(product.id)
        display_name = f"{product.name} ({variant})" if variant else product.name

        if cart_key not in self.cart:
            self.cart[cart_key] = {
                'product_id': str(product.id),
                'quantity': 0,
                'price': str(product.price_bdt),
                'name': display_name,
                'variant': variant,
                'weight': product.jar_weight_grams or 600,
                'gross_weight': getattr(product, 'gross_weight_grams', 850) or 850,
                'image': product.primary_image_url,
                'slug': product.slug,
            }
        else:
            # Sync price & naming
            self.cart[cart_key]['price'] = str(product.price_bdt)
            self.cart[cart_key]['name'] = display_name
            self.cart[cart_key]['variant'] = variant
            self.cart[cart_key]['product_id'] = str(product.id)

        if override_quantity:
            self.cart[cart_key]['quantity'] = quantity
        else:
            self.cart[cart_key]['quantity'] += quantity

        # Update weights in session if product weight updated
        self.cart[cart_key]['weight'] = product.jar_weight_grams or 600
        self.cart[cart_key]['gross_weight'] = getattr(product, 'gross_weight_grams', 850) or 850

        if self.cart[cart_key]['quantity'] <= 0:
            self.remove(cart_key)
        else:
            self.save()

    def remove(self, product_or_key):
        if hasattr(product_or_key, 'id'):
            key = str(product_or_key.id)
        else:
            key = str(product_or_key)

        if key in self.cart:
            del self.cart[key]
            self.save()
        else:
            keys_to_remove = [k for k, v in self.cart.items() if k == key or str(v.get('product_id')) == key]
            if keys_to_remove:
                for k in keys_to_remove:
                    del self.cart[k]
                if not self.cart:
                    self.session.pop('coupon_code', None)
                self.save()

    def clear(self):
        self.session.pop('pickpickles_cart', None)
        self.session.pop('coupon_code', None)
        self.save()

    def save(self):
        self.session.modified = True

    def __iter__(self):
        product_ids = list({str(item_data.get('product_id', k.split('_')[0])) for k, item_data in self.cart.items()})
        products = Product.objects.filter(id__in=product_ids)
        product_map = {str(p.id): p for p in products}

        needs_save = False
        for cart_key, item_data in list(self.cart.items()):
            pid = str(item_data.get('product_id', cart_key.split('_')[0]))
            if pid in product_map:
                prod = product_map[pid]
                item = item_data.copy()
                item['key'] = cart_key
                item['product'] = prod
                live_price = prod.price_bdt
                item['price'] = live_price
                item['total_price'] = live_price * item['quantity']
                item['variant'] = item_data.get('variant', '')
                item['name'] = item_data.get('name') or (f"{prod.name} ({item['variant']})" if item['variant'] else prod.name)
                item['weight'] = prod.jar_weight_grams or 600
                item['net_weight'] = prod.jar_weight_grams or 600
                item['gross_weight'] = getattr(prod, 'gross_weight_grams', 850) or 850
                item['total_weight_grams'] = item['gross_weight'] * item['quantity']
                item['total_net_weight_grams'] = item['net_weight'] * item['quantity']
                item['total_gross_weight_grams'] = item['gross_weight'] * item['quantity']
                
                # Sync session if price in session was old
                if str(item_data.get('price')) != str(live_price):
                    self.cart[cart_key]['price'] = str(live_price)
                    needs_save = True

                yield item

        if needs_save:
            self.save()

    def __len__(self):
        return sum(int(item.get('quantity', 0)) for item in self.cart.values())

    def get_product_quantity(self, product_id, exclude_key=None) -> int:
        target_pid = str(product_id)
        total_qty = 0
        for k, v in self.cart.items():
            if exclude_key and k == exclude_key:
                continue
            pid = str(v.get('product_id', k.split('_')[0]))
            if pid == target_pid:
                total_qty += max(0, int(v.get('quantity', 0)))
        return total_qty

    def clamp_product_quantity(self, product_id, max_qty: int):
        target_pid = str(product_id)
        remaining = max(0, int(max_qty))
        changed = False
        for k in list(self.cart.keys()):
            v = self.cart[k]
            pid = str(v.get('product_id', k.split('_')[0]))
            if pid != target_pid:
                continue
            cur = max(0, int(v.get('quantity', 0)))
            if remaining <= 0:
                del self.cart[k]
                changed = True
            elif cur > remaining:
                self.cart[k]['quantity'] = remaining
                remaining = 0
                changed = True
            else:
                remaining -= cur
        if changed:
            if not self.cart:
                self.session.pop('coupon_code', None)
            self.save()

    def get_subtotal(self):
        product_ids = list({str(item_data.get('product_id', k.split('_')[0])) for k, item_data in self.cart.items()})
        products = Product.objects.filter(id__in=product_ids)
        product_map = {str(p.id): p for p in products}
        total = Decimal('0')
        for cart_key, item in self.cart.items():
            qty = int(item.get('quantity', 0))
            if qty <= 0:
                continue
            pid = str(item.get('product_id', cart_key.split('_')[0]))
            if pid in product_map:
                price = product_map[pid].price_bdt
            else:
                price = Decimal(str(item.get('price', '0')))
            total += price * qty
        return total

    def get_total_net_weight_grams(self):
        product_ids = list({str(item_data.get('product_id', k.split('_')[0])) for k, item_data in self.cart.items()})
        products = Product.objects.filter(id__in=product_ids)
        product_map = {str(p.id): p for p in products}
        
        total_grams = 0
        for cart_key, item in self.cart.items():
            qty = int(item.get('quantity', 0))
            if qty <= 0:
                continue
            pid = str(item.get('product_id', cart_key.split('_')[0]))
            if pid in product_map:
                w = product_map[pid].jar_weight_grams or 600
            else:
                w = int(item.get('weight', 600))
            total_grams += w * qty
        return total_grams

    def get_total_gross_weight_grams(self):
        product_ids = list({str(item_data.get('product_id', k.split('_')[0])) for k, item_data in self.cart.items()})
        products = Product.objects.filter(id__in=product_ids)
        product_map = {str(p.id): p for p in products}
        
        total_grams = 0
        for cart_key, item in self.cart.items():
            qty = int(item.get('quantity', 0))
            if qty <= 0:
                continue
            pid = str(item.get('product_id', cart_key.split('_')[0]))
            if pid in product_map:
                w = getattr(product_map[pid], 'gross_weight_grams', 850) or 850
            else:
                w = int(item.get('gross_weight', 850))
            total_grams += w * qty
        return total_grams

    def get_total_weight_grams(self):
        # Default delivery/parcel weight calculation uses gross weight (850g per jar)
        return self.get_total_gross_weight_grams()

    def get_total_weight_kg(self):
        return round(self.get_total_gross_weight_grams() / 1000.0, 2)

    def get_billing_weight_kg(self):
        total_g = self.get_total_gross_weight_grams()
        if total_g <= 0:
            return 1
        return max(1, math.ceil(total_g / 1000.0))

    def is_free_delivery(self):
        promo = PromotionSetting.get_settings()
        return promo.is_free_delivery_qualified(len(self))

    def items_needed_for_free_delivery(self):
        promo = PromotionSetting.get_settings()
        if not (promo.is_active and promo.free_delivery_enabled):
            return 0
        if len(self) < promo.free_delivery_min_jars:
            return promo.free_delivery_min_jars - len(self)
        return 0

    def get_delivery_fee(self, zone='INSIDE_DHAKA'):
        if self.is_free_delivery():
            return Decimal('0.00')
        promo = PromotionSetting.get_settings()
        return promo.calculate_delivery_fee(len(self), self.get_total_weight_grams(), zone)

    def get_coupon_code(self) -> str:
        return (self.session.get('coupon_code') or '').strip().upper()

    def get_coupon(self):
        code = self.get_coupon_code()
        if not code:
            return None
        try:
            coupon = Coupon.objects.filter(code__iexact=code, is_active=True).first()
            if coupon and coupon.is_valid_now()[0]:
                return coupon
        except Exception:
            pass
        return None

    def get_coupon_discount(self) -> Decimal:
        coupon = self.get_coupon()
        if not coupon:
            return Decimal('0.00')
        discount, err = coupon.calculate_discount(self.get_subtotal(), len(self))
        if err:
            return Decimal('0.00')
        return discount

    def get_bundle_discount(self) -> Decimal:
        promo = PromotionSetting.get_settings()
        return promo.calculate_discount(len(self), self.get_subtotal())

    def get_discount(self):
        bundle_disc = self.get_bundle_discount()
        coupon_disc = self.get_coupon_discount()
        return min(self.get_subtotal(), bundle_disc + coupon_disc)

    def apply_coupon(self, code: str, customer_phone: str = ''):
        code = (code or '').strip().upper()
        if not code:
            return False, "Please enter a coupon code.", Decimal('0.00')
        try:
            coupon = Coupon.objects.filter(code__iexact=code).first()
            if not coupon:
                return False, f"Coupon '{code}' does not exist.", Decimal('0.00')
            valid, msg = coupon.is_valid_now()
            if not valid:
                return False, msg, Decimal('0.00')
            if coupon.previous_customers_only or coupon.one_use_per_customer:
                cust_ok, cust_err = coupon.validate_for_customer(customer_phone)
                if not cust_ok:
                    self.remove_coupon()
                    return False, cust_err, Decimal('0.00')
            discount, err = coupon.calculate_discount(self.get_subtotal(), len(self))
            if err:
                return False, err, Decimal('0.00')
            self.session['coupon_code'] = coupon.code
            self.session.modified = True
            return True, f"🎉 Coupon '{coupon.code}' applied! You saved ৳{discount:.0f}.", discount
        except Exception as e:
            return False, str(e), Decimal('0.00')

    def remove_coupon(self):
        if 'coupon_code' in self.session:
            del self.session['coupon_code']
            self.session.modified = True

    def get_total_price(self, zone='INSIDE_DHAKA'):
        subtotal = self.get_subtotal()
        discount = self.get_discount()
        delivery_fee = self.get_delivery_fee(zone)
        return max(Decimal('0.00'), subtotal - discount + delivery_fee)
