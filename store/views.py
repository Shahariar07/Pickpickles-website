import json
import re
from decimal import Decimal
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse, HttpResponseServerError
from django.urls import reverse
from django.utils import timezone
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from .models import Product, Category, Order, OrderItem, Review, PromotionSetting, ComboPack
from .cart import Cart
from .forms import CheckoutForm, ReviewForm


def _get_promo_payload():
    promo = PromotionSetting.get_settings()
    is_active = bool(promo.is_active)
    return {
        'is_active': is_active,
        'campaign_name': promo.campaign_name,
        'hero_badge_text': promo.hero_badge_text if is_active else '',
        'hero_badge_enabled': bool(promo.hero_badge_enabled and is_active),
        'announcement_bar_text': promo.announcement_bar_text if is_active else '',
        'announcement_bar_enabled': bool(promo.announcement_bar_enabled and is_active),
        'bundle_discount_enabled': bool(promo.bundle_discount_enabled and is_active),
        'bundle_min_jars': promo.bundle_min_jars,
        'bundle_discount_amount': float(promo.bundle_discount_amount) if is_active else 0.0,
        'bundle_discount_label': promo.get_discount_label() if is_active else '',
        'bundle_apply_mode': promo.bundle_apply_mode,
        'inside_dhaka_delivery_fee': float(promo.inside_dhaka_delivery_fee),
        'inside_dhaka_extra_per_jar': float(promo.inside_dhaka_extra_per_jar),
        'inside_dhaka_delivery_days': promo.dhaka_eta_display,
        'outside_dhaka_delivery_fee': float(promo.outside_dhaka_delivery_fee),
        'outside_dhaka_extra_per_jar': float(promo.outside_dhaka_extra_per_jar),
        'outside_dhaka_delivery_days': promo.outside_eta_display,
        'combined_delivery_days': promo.combined_eta_range,
        'extra_jar_start_from': promo.extra_jar_start_from,
        'standard_delivery_fee': float(promo.standard_delivery_fee),
        'short_delivery_badge': promo.short_delivery_badge,
        'inside_dhaka_rate_summary': promo.inside_dhaka_rate_summary,
        'outside_dhaka_rate_summary': promo.outside_dhaka_rate_summary,
        'is_uniform_flat_delivery': promo.is_uniform_flat_delivery,
        'free_delivery_enabled': bool(promo.free_delivery_enabled and is_active),
        'free_delivery_min_jars': promo.free_delivery_min_jars,
        'free_delivery_apply_mode': promo.free_delivery_apply_mode,
        'free_delivery_qty_text': promo.free_delivery_qty_text,
        'delivery_notice_text': promo.effective_delivery_notice,
        'advance_payment_discount_enabled': bool(promo.advance_payment_discount_enabled and is_active),
        'advance_payment_discount_percent': float(promo.advance_payment_discount_percent or 0) if is_active else 0.0,
        'advance_payment_discount_label': promo.get_advance_payment_label() if is_active else '',
    }


from django.db.models import Avg, Count, Q, Sum, Value, IntegerField, Case, When
from django.db.models.functions import Coalesce
from django.core.cache import cache


def index(request):
    cached_data = cache.get('pkp_home_catalog_v1')
    if cached_data is None:
        # Single optimized query for all in-stock products (avoids duplicate OrderItem JOIN+SUM scans)
        # Keep featured products on top; sort low-to-high by price (cheaper jars first, higher-priced lower down)
        all_products_list = list(
            Product.objects.filter(is_in_stock=True).select_related('category').annotate(
                total_sold=Coalesce(
                    Sum('order_items__quantity', filter=Q(order_items__order__is_deleted=False) & (
                        Q(order_items__order__order_status__in=['DELIVERED', 'OUT_FOR_DELIVERY']) |
                        Q(order_items__order__payment_status='PAID')
                    )),
                    Value(0),
                    output_field=IntegerField()
                ),
            ).order_by('-is_featured', 'price_bdt', '-total_sold', 'id')
        )

        # Derive top 3 best sellers from the same evaluated product list (zero extra JOIN queries)
        top_best_sellers = sorted(
            all_products_list,
            key=lambda p: (-(getattr(p, 'total_sold', 0) or 0), -int(bool(p.is_featured)), p.id)
        )[:3]

        top_3_ids = []
        for idx, p in enumerate(top_best_sellers, start=1):
            p.best_seller_rank = idx
            top_3_ids.append(p.id)

        # Preload review stats for top 3 hero pickles in a single tiny aggregate query
        if top_3_ids:
            review_stats = {
                row['product_id']: row
                for row in Review.objects.filter(
                    is_approved=True, product_id__in=top_3_ids
                ).values('product_id').annotate(
                    cnt=Count('id'),
                    avg=Avg('rating')
                )
            }
            for p in top_best_sellers:
                st = review_stats.get(p.id)
                p._annotated_reviews_count = st['cnt'] if st else 0
                p._annotated_avg_rating = round(st['avg'], 1) if (st and st['avg']) else p.crunch_rating

        best_seller = top_best_sellers[0] if top_best_sellers else None
        total_products_count = len(all_products_list)

        category_order = Case(
            When(slug='dill-pickles', then=Value(1)),
            When(slug='fruit-pickles', then=Value(2)),
            When(slug='vegetable-pickles', then=Value(3)),
            When(slug='spicy-garlic-pickles', then=Value(4)),
            When(slug='pickled-eggs', then=Value(5)),
            default=Value(99),
            output_field=IntegerField()
        )
        categories = list(
            Category.objects.annotate(
                product_count=Count('products', filter=Q(products__is_in_stock=True)),
                display_order=category_order
            ).filter(product_count__gt=0).order_by('display_order', 'id')
        )
        recent_reviews = list(
            Review.objects.filter(is_approved=True).select_related('product').order_by('-created_at')[:6]
        )
        total_reviews_count = Review.objects.filter(is_approved=True).count()

        cached_data = {
            'best_seller': best_seller,
            'top_best_sellers': top_best_sellers,
            'top_3_ids': top_3_ids,
            'all_products_list': all_products_list,
            'total_products_count': total_products_count,
            'categories': categories,
            'recent_reviews': recent_reviews,
            'total_reviews_count': total_reviews_count,
        }
        cache.set('pkp_home_catalog_v1', cached_data, 60)

    selected_cat = request.GET.get('category')
    all_products = cached_data['all_products_list']
    if selected_cat:
        all_products = [p for p in all_products if p.category and p.category.slug == selected_cat]

    utm_content = (request.GET.get('utm_content') or '').lower()
    pack_param = (request.GET.get('pack') or '').strip().lower()

    # Dynamic Dashboard-managed Combo Packs (no hardcoded packs)
    active_packs = list(ComboPack.objects.filter(is_active=True).prefetch_related('products'))
    pack_by_slug = {cp.slug.lower(): cp for cp in active_packs}

    matched_dynamic_pack = None
    if pack_param in ('0', 'all', 'none'):
        if hasattr(request, 'session'):
            request.session.pop('pkp_active_pack_slug', None)
    else:
        if pack_param and pack_param in pack_by_slug:
            matched_dynamic_pack = pack_by_slug[pack_param]
        elif utm_content:
            for cp in active_packs:
                if cp.matches_utm(utm_content):
                    matched_dynamic_pack = cp
                    break

        if matched_dynamic_pack and hasattr(request, 'session'):
            request.session['pkp_active_pack_slug'] = matched_dynamic_pack.slug

    active_combo_pack = None
    session_pack_slug = (request.session.get('pkp_active_pack_slug') or '').lower() if hasattr(request, 'session') else ''
    if session_pack_slug and session_pack_slug in pack_by_slug:
        cand = pack_by_slug[session_pack_slug]
        if cand.jar_count > 0:
            active_combo_pack = cand

    combo_packs_to_display = []
    seen_pack_ids = set()
    if active_combo_pack:
        combo_packs_to_display.append(active_combo_pack)
        seen_pack_ids.add(active_combo_pack.id)
    for cp in active_packs:
        if cp.show_for_all_visitors and cp.jar_count > 0 and cp.id not in seen_pack_ids:
            combo_packs_to_display.append(cp)
            seen_pack_ids.add(cp.id)

    context = {
        'best_seller': cached_data['best_seller'],
        'top_best_sellers': cached_data['top_best_sellers'],
        'top_3_ids': cached_data['top_3_ids'],
        'all_products': all_products,
        'total_products_count': cached_data['total_products_count'],
        'categories': cached_data['categories'],
        'selected_cat': selected_cat,
        'recent_reviews': cached_data['recent_reviews'],
        'total_reviews_count': cached_data['total_reviews_count'],
        'active_combo_pack': active_combo_pack,
        'combo_packs_to_display': combo_packs_to_display,
    }
    return render(request, 'store/index.html', context)


def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug)
    if not product.is_in_stock and not (request.user.is_authenticated and request.user.is_staff):
        messages.info(request, f'"{product.name}" বর্তমানে স্টোরে প্রদর্শিত নেই।')
        return redirect('store:index')
    related_products = Product.objects.filter(is_in_stock=True).exclude(id=product.id).order_by('-is_featured', 'price_bdt', 'id')[:6]
    reviews = product.reviews.filter(is_approved=True).order_by('-created_at')

    top_best_sellers_qs = Product.objects.filter(is_in_stock=True).annotate(
        total_sold=Coalesce(
            Sum('order_items__quantity', filter=Q(order_items__order__is_deleted=False) & (
                Q(order_items__order__order_status__in=['DELIVERED', 'OUT_FOR_DELIVERY']) |
                Q(order_items__order__payment_status='PAID')
            )),
            Value(0),
            output_field=IntegerField()
        )
    ).order_by('-total_sold', '-is_featured', 'id')
    top_3 = list(top_best_sellers_qs[:3])

    is_best_seller = (len(top_3) > 0 and top_3[0].id == product.id)
    is_top_2 = (len(top_3) > 1 and top_3[1].id == product.id)
    is_top_3 = (len(top_3) > 2 and top_3[2].id == product.id)
    best_seller = top_3[0] if top_3 else None

    import uuid
    import time
    view_content_event_id = f"vc_{product.id}_{int(time.time())}_{uuid.uuid4().hex[:8]}"

    # Persist visitor_id & fbclid in session so server CAPI ViewContent matches browser external_id & fbc
    if not request.session.get('visitor_id'):
        vid = (request.COOKIES.get('_pkp_vid') or '').strip()
        if not vid:
            vid = f"pkp_{uuid.uuid4().hex[:14]}"
        request.session['visitor_id'] = vid

    url_fbclid = (request.GET.get('fbclid') or '').strip()
    if url_fbclid and not request.session.get('meta_fbc'):
        request.session['meta_fbc'] = f"fb.1.{int(time.time() * 1000)}.{url_fbclid}"

    has_fbp = bool((request.COOKIES.get('_fbp') or request.session.get('meta_fbp') or '').strip())
    needs_client_capi_vc = not has_fbp

    if has_fbp:
        # Dispatch Server-Side Meta CAPI ViewContent event immediately when _fbp is already known
        try:
            from .meta_capi import send_meta_view_content_capi
            send_meta_view_content_capi(request, product, view_content_event_id)
        except Exception:
            pass

    context = {
        'product': product,
        'is_best_seller': is_best_seller,
        'is_top_2': is_top_2,
        'is_top_3': is_top_3,
        'best_seller': best_seller,
        'related_products': related_products,
        'reviews': reviews,
        'meta_view_content_event_id': view_content_event_id,
        'needs_client_capi_vc': needs_client_capi_vc,
    }
    return render(request, 'store/product_detail.html', context)


def reviews_view(request):
    """
    Dedicated public Reviews / Wall of Love page.
    Displays all approved customer reviews with overall ratings and a quick review submission form.
    """
    reviews = Review.objects.filter(is_approved=True).select_related('product').order_by('-created_at')
    total_reviews_count = reviews.count()
    
    avg_rating = 5.0
    if total_reviews_count > 0:
        total_stars = sum(r.rating for r in reviews)
        avg_rating = round(total_stars / total_reviews_count, 1)

    five_star_count = reviews.filter(rating=5).count()
    five_star_pct = round((five_star_count / total_reviews_count) * 100) if total_reviews_count > 0 else 100

    initial_data = {}
    selected_prod_id = request.GET.get('product')
    if selected_prod_id and selected_prod_id.isdigit():
        initial_data['product'] = int(selected_prod_id)

    review_form = ReviewForm(initial=initial_data)

    if request.method == 'POST':
        # 1. Rate Limiting & Honeypot Bot Protection for Public Reviews
        from store.security import verify_cloudflare_turnstile, check_review_rate_limit, record_review_submission
        is_rev_allowed, rev_err = check_review_rate_limit(request)
        if not is_rev_allowed:
            messages.error(request, rev_err)
            return redirect('store:reviews')

        # 2. Cloudflare Turnstile Bot Protection (Smart Non-blocking)
        is_turnstile_valid, cf_err = verify_cloudflare_turnstile(request, expected_action="review")
        if not is_turnstile_valid:
            messages.error(request, cf_err or "Please complete the security check.")
            return redirect('store:reviews')

        review_form = ReviewForm(request.POST, request.FILES)
        if review_form.is_valid():
            new_rev = review_form.save(commit=False)
            # Review requires admin approval before going live on website
            new_rev.is_approved = False
            new_rev.save()
            record_review_submission(request)
            messages.success(
                request,
                'Thank you! Your review has been submitted and will be published on our website after admin verification. (আপনার রিভিউটি সফলভাবে জমা হয়েছে, অ্যাডমিন অনুমোদনের পর ওয়েবসাইটে প্রকাশিত হবে।) 🥒✨'
            )
            return redirect('store:reviews')
        else:
            first_err = None
            for field_errs in review_form.errors.values():
                if field_errs:
                    first_err = field_errs[0]
                    break
            messages.error(request, first_err or 'Please check your review form details and try again.')

    # Pagination (12 reviews per page)
    paginator = Paginator(reviews, 12)
    page_number = request.GET.get('page', 1)
    try:
        page_obj = paginator.page(page_number)
    except PageNotAnInteger:
        page_obj = paginator.page(1)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages)

    try:
        elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)
    except Exception:
        elided_page_range = paginator.page_range

    context = {
        'reviews': page_obj,
        'page_obj': page_obj,
        'paginator': paginator,
        'is_paginated': page_obj.has_other_pages(),
        'elided_page_range': elided_page_range,
        'total_reviews_count': total_reviews_count,
        'avg_rating': avg_rating,
        'five_star_count': five_star_count,
        'five_star_pct': five_star_pct,
        'review_form': review_form,
    }
    return render(request, 'store/reviews.html', context)


from .models import Product, Category, Order, OrderItem, Review, calculate_pathao_delivery_fee
from .pathao import PathaoCourierService


def cart_view(request):
    cart = Cart(request)
    selected_zone = request.GET.get('zone', 'INSIDE_DHAKA')
    if selected_zone not in ('INSIDE_DHAKA', 'OUTSIDE_DHAKA'):
        selected_zone = 'INSIDE_DHAKA'
    subtotal = cart.get_subtotal()
    discount = cart.get_discount()
    total_weight_grams = cart.get_total_weight_grams()
    total_weight_kg = cart.get_total_weight_kg()
    billing_weight_kg = cart.get_billing_weight_kg()
    delivery_fee = cart.get_delivery_fee(selected_zone)
    delivery_fee_inside = cart.get_delivery_fee('INSIDE_DHAKA')
    delivery_fee_outside = cart.get_delivery_fee('OUTSIDE_DHAKA')
    cart_net_total = max(Decimal('0.00'), subtotal - discount)
    grand_total = cart.get_total_price(selected_zone)
    return render(request, 'store/cart.html', {
        'cart': cart,
        'selected_zone': selected_zone,
        'cart_subtotal': subtotal,
        'cart_discount': discount,
        'cart_net_total': cart_net_total,
        'cart_total_items': len(cart),
        'total_weight_grams': total_weight_grams,
        'total_weight_kg': total_weight_kg,
        'billing_weight_kg': billing_weight_kg,
        'delivery_fee': delivery_fee,
        'delivery_fee_inside': delivery_fee_inside,
        'delivery_fee_outside': delivery_fee_outside,
        'grand_total': grand_total,
        'free_delivery_unlocked': cart.is_free_delivery(),
        'items_needed_for_free_delivery': cart.items_needed_for_free_delivery(),
        'add_more_products': Product.objects.filter(is_in_stock=True).order_by('-is_featured', 'price_bdt', 'name'),
    })


@require_POST
def cart_add_combo_pack(request, slug):
    """Add all jars of a dashboard-created ComboPack in 1 click and proceed straight to checkout."""
    pack = ComboPack.objects.filter(slug=slug, is_active=True).prefetch_related('products').first()
    products = pack.active_products if pack else []
    blocked_names = [p.name for p in products if p.is_stock_out_blocked]
    if not products or blocked_names:
        err_txt = f'Sorry, this pack is unavailable right now because the following item(s) are out of stock: {", ".join(blocked_names)}.' if blocked_names else 'Pack currently unavailable.'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'error': err_txt}, status=400)
        messages.error(request, err_txt)
        return redirect('store:index')

    cart = Cart(request)
    exceeded_msgs = []
    for p in products:
        if not p.allow_preorder and (cart.get_product_quantity(p.id) + 1 > p.stock_count):
            exceeded_msgs.append(f'{p.name} (only {p.stock_count} left)')
    if exceeded_msgs:
        err_txt = f'Sorry, not enough stock available for: {", ".join(exceeded_msgs)}.'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'error': err_txt}, status=400)
        messages.error(request, err_txt)
        return redirect('store:index')

    total_val = 0.0
    content_ids = []
    for prod in products:
        cart.add(product=prod, quantity=1, override_quantity=False)
        total_val += float(prod.price_bdt or 0)
        content_ids.append(str(prod.catalog_id or f"JAR-{prod.id}"))

    import uuid as _uuid, time as _time
    meta_atc_event_id = f"atc_pack_{pack.slug}_{int(_time.time())}_{_uuid.uuid4().hex[:8]}"
    try:
        from .meta_capi import send_meta_funnel_event_capi
        send_meta_funnel_event_capi(
            request,
            'AddToCart',
            meta_atc_event_id,
            {
                'content_name': pack.name,
                'content_ids': content_ids,
                'content_type': 'product',
                'value': round(total_val, 2),
                'currency': 'BDT',
            },
            override_source_url=request.META.get('HTTP_REFERER') or None,
        )
    except Exception:
        pass

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'success': True,
            'meta_event_id': meta_atc_event_id,
            'content_ids': content_ids,
            'value': round(total_val, 2),
            'pack_name': pack.name,
            'redirect_url': reverse('store:checkout'),
        })
    return redirect('store:checkout')


def cart_add(request, product_id):
    from django.utils.http import url_has_allowed_host_and_scheme
    cart = Cart(request)
    product = get_object_or_404(Product, id=product_id)

    # Block cart addition if product is hidden OR marked Stock Out (stock=0 and allow_preorder=False)
    if product.is_stock_out_blocked:
        err_msg = f'Sorry, "{product.name}" is currently out of stock.'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('format') == 'json':
            return JsonResponse({
                'success': False,
                'error': err_msg,
            }, status=400)
        messages.error(request, err_msg)
        return redirect('store:index')
    
    try:
        raw_qty = int(request.POST.get('quantity', 1))
    except (ValueError, TypeError):
        raw_qty = 1
    quantity = max(1, min(raw_qty, 100))
    override = request.POST.get('override', 'false') == 'true'
    variant = request.POST.get('variant', '').strip()
    cart_key = f"{product.id}_{variant}" if variant else str(product.id)

    # Enforce available stock ceiling when Pre-Order is disabled (Stock Out mode: allow_preorder=False)
    if not product.allow_preorder:
        other_qty = cart.get_product_quantity(product.id, exclude_key=cart_key if override else None)
        desired_total = quantity if override else (other_qty + quantity)
        if desired_total > product.stock_count:
            existing_total = cart.get_product_quantity(product.id)
            jar_word = 'jar' if product.stock_count == 1 else 'jars'
            if existing_total >= product.stock_count:
                err_msg = (
                    f'Sorry, only {product.stock_count} {jar_word} of "{product.name}" left in stock '
                    f'(already in your cart).'
                )
            elif existing_total == 0:
                err_msg = f'Sorry, only {product.stock_count} {jar_word} of "{product.name}" available in stock.'
            else:
                left_to_add = max(0, product.stock_count - existing_total)
                err_msg = (
                    f'Sorry, only {product.stock_count} {jar_word} of "{product.name}" available in stock '
                    f'(you can add up to {left_to_add} more).'
                )
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('format') == 'json':
                return JsonResponse({
                    'success': False,
                    'error': err_msg,
                    'max_available': product.stock_count,
                }, status=400)
            messages.error(request, err_msg)
            raw_next = request.POST.get('next') or request.META.get('HTTP_REFERER') or ''
            if raw_next and url_has_allowed_host_and_scheme(raw_next, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                return redirect(raw_next)
            return redirect('store:cart_view')

    cart.add(product=product, quantity=quantity, override_quantity=override, variant=variant)
    is_preorder = False

    variant_label = variant
    item_display_name = f"{product.name} ({variant_label})" if variant_label else product.name
    
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('format') == 'json':
        items_data = [
            {
                'product_id': item['product'].id,
                'item_key': item.get('key', str(item['product'].id)),
                'name': item.get('name', item['product'].name),
                'variant': item.get('variant', ''),
                'price': float(item['price']),
                'quantity': item['quantity'],
                'total_price': float(item['total_price']),
                'image_url': item['product'].primary_image_url,
                'weight': item['product'].jar_weight_grams,
                'slug': item['product'].slug,
                'is_preorder': False,
            }
            for item in cart
        ]
        msg = f'Added {item_display_name} to your pickle jar bag!'
        import uuid as _uuid, time as _time
        meta_atc_event_id = f"atc_{product.id}_{int(_time.time())}_{_uuid.uuid4().hex[:8]}"
        try:
            from .meta_capi import send_meta_funnel_event_capi
            send_meta_funnel_event_capi(
                request,
                'AddToCart',
                meta_atc_event_id,
                {
                    'content_name': str(item_display_name),
                    'content_ids': [str(product.catalog_id or f"JAR-{product.id}")],
                    'content_type': 'product',
                    'value': round(float(product.price_bdt) * int(quantity or 1), 2),
                    'currency': 'BDT',
                },
                override_source_url=request.META.get('HTTP_REFERER') or None,
            )
        except Exception:
            pass
        return JsonResponse({
            'success': True,
            'message': msg,
            'cart_total_items': len(cart),
            'cart_subtotal': float(cart.get_subtotal()),
            'cart_discount': float(cart.get_discount()),
            'cart_bundle_discount': float(cart.get_bundle_discount()),
            'cart_coupon_discount': float(cart.get_coupon_discount()),
            'applied_coupon_code': cart.get_coupon_code(),
            'total_weight_grams': cart.get_total_weight_grams(),
            'total_weight_kg': cart.get_total_weight_kg(),
            'billing_weight_kg': cart.get_billing_weight_kg(),
            'delivery_fee': float(cart.get_delivery_fee('INSIDE_DHAKA')),
            'grand_total': float(cart.get_total_price('INSIDE_DHAKA')),
            'free_delivery_unlocked': cart.is_free_delivery(),
            'items_needed_for_free_delivery': cart.items_needed_for_free_delivery(),
            'offer_info': _get_promo_payload(),
            'items': items_data,
            'added_product': {
                'id': product.id,
                'content_id': product.catalog_id,
                'name': item_display_name,
                'price': float(product.price_bdt),
                'quantity': quantity,
                'variant': variant_label,
                'is_preorder': False,
            },
            'meta_event_id': meta_atc_event_id,
        })
        
    flash_msg = f'Added "{item_display_name}" to your jar cart!'
    messages.success(request, flash_msg)
    if request.POST.get('buy_now') == '1':
        return redirect('store:checkout')
    raw_next = request.POST.get('next') or request.META.get('HTTP_REFERER') or ''
    if raw_next and url_has_allowed_host_and_scheme(raw_next, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(raw_next)
    return redirect('store:cart_view')


@require_POST
def cart_remove(request, product_id):
    cart = Cart(request)
    product = get_object_or_404(Product, id=product_id)
    cart.remove(product)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        items_data = [
            {
                'product_id': item['product'].id,
                'name': item['product'].name,
                'price': float(item['price']),
                'quantity': item['quantity'],
                'total_price': float(item['total_price']),
                'image_url': item['product'].primary_image_url,
                'weight': item['product'].jar_weight_grams,
                'slug': item['product'].slug,
                'is_preorder': False,
            }
            for item in cart
        ]
        return JsonResponse({
            'success': True,
            'cart_total_items': len(cart),
            'cart_subtotal': float(cart.get_subtotal()),
            'cart_discount': float(cart.get_discount()),
            'cart_bundle_discount': float(cart.get_bundle_discount()),
            'cart_coupon_discount': float(cart.get_coupon_discount()),
            'applied_coupon_code': cart.get_coupon_code(),
            'total_weight_grams': cart.get_total_weight_grams(),
            'total_weight_kg': cart.get_total_weight_kg(),
            'billing_weight_kg': cart.get_billing_weight_kg(),
            'delivery_fee': float(cart.get_delivery_fee('INSIDE_DHAKA')),
            'grand_total': float(cart.get_total_price('INSIDE_DHAKA')),
            'free_delivery_unlocked': cart.is_free_delivery(),
            'items_needed_for_free_delivery': cart.items_needed_for_free_delivery(),
            'offer_info': _get_promo_payload(),
            'items': items_data,
        })

    messages.info(request, f'Removed "{product.name}" from your cart.')
    return redirect('store:cart_view')


@require_POST
def cart_update_ajax(request):
    cart = Cart(request)
    try:
        data = json.loads(request.body) if request.body else {}
        action = data.get('action') # 'increase', 'decrease', 'remove', 'sync', 'get_cart'
        zone = data.get('zone', 'INSIDE_DHAKA')
        raw_key = str(data.get('item_key') or data.get('product_id') or '').strip()

        item_qty = 0
        item_total = 0.0
        cart_key = raw_key

        if action not in ('sync', 'get_cart') and raw_key and raw_key != 'None':
            # Check if raw_key exists directly in cart
            if raw_key in cart.cart:
                cart_key = raw_key
                pid = cart.cart[cart_key].get('product_id', cart_key.split('_')[0])
                variant = cart.cart[cart_key].get('variant', '')
            else:
                matching = [k for k, v in cart.cart.items() if k == raw_key or str(v.get('product_id')) == raw_key]
                if matching:
                    cart_key = matching[0]
                    pid = cart.cart[cart_key].get('product_id', cart_key.split('_')[0])
                    variant = cart.cart[cart_key].get('variant', '')
                else:
                    cart_key = raw_key
                    pid = raw_key
                    variant = None

            product = get_object_or_404(Product, id=pid)
            current_qty = cart.cart.get(cart_key, {}).get('quantity', 0)
            
            if action == 'increase':
                if product.is_stock_out_blocked:
                    return JsonResponse({
                        'success': False,
                        'error': f'Sorry, "{product.name}" is currently out of stock.',
                    }, status=200)
                if not product.allow_preorder and cart.get_product_quantity(product.id) >= product.stock_count:
                    jar_word = 'jar' if product.stock_count == 1 else 'jars'
                    return JsonResponse({
                        'success': False,
                        'error': f'Sorry, only {product.stock_count} {jar_word} of "{product.name}" left in stock.',
                        'max_available': product.stock_count,
                    }, status=200)
                if current_qty < 100:
                    cart.add(product=product, quantity=1, override_quantity=False, variant=variant)
            elif action == 'decrease':
                if current_qty > 1:
                    cart.add(product=product, quantity=current_qty - 1, override_quantity=True, variant=variant)
                else:
                    cart.remove(cart_key)
            elif action == 'remove':
                cart.remove(cart_key)

            item_qty = cart.cart.get(cart_key, {}).get('quantity', 0)
            item_total = float(Decimal(cart.cart.get(cart_key, {}).get('price', 0)) * item_qty) if cart_key in cart.cart else 0
        else:
            item_qty = len(cart)
            item_total = float(cart.get_subtotal())

        items_data = [
            {
                'product_id': item['product'].id,
                'item_key': item.get('key', str(item['product'].id)),
                'name': item.get('name', item['product'].name),
                'variant': item.get('variant', ''),
                'price': float(item['price']),
                'quantity': item['quantity'],
                'total_price': float(item['total_price']),
                'image_url': item['product'].primary_image_url,
                'weight': item['product'].jar_weight_grams,
                'slug': item['product'].slug,
                'is_preorder': False,
            }
            for item in cart
        ]

        delivery_fee = float(cart.get_delivery_fee(zone))
        subtotal = float(cart.get_subtotal())
        discount = float(cart.get_discount())
        grand_total = float(cart.get_total_price(zone))

        return JsonResponse({
            'success': True,
            'cart_total_items': len(cart),
            'cart_subtotal': subtotal,
            'cart_discount': discount,
            'cart_bundle_discount': float(cart.get_bundle_discount()),
            'cart_coupon_discount': float(cart.get_coupon_discount()),
            'applied_coupon_code': cart.get_coupon_code(),
            'total_weight_grams': cart.get_total_weight_grams(),
            'total_weight_kg': cart.get_total_weight_kg(),
            'billing_weight_kg': cart.get_billing_weight_kg(),
            'delivery_fee': delivery_fee,
            'grand_total': grand_total,
            'free_delivery_unlocked': cart.is_free_delivery(),
            'items_needed_for_free_delivery': cart.items_needed_for_free_delivery(),
            'offer_info': _get_promo_payload(),
            'item_quantity': item_qty,
            'item_total': item_total,
            'item_key': cart_key,
            'items': items_data,
        })
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)


def shipping_calc_ajax(request):
    cart = Cart(request)
    zone = request.GET.get('zone', 'INSIDE_DHAKA')
    weight_grams = cart.get_total_weight_grams()
    weight_kg = cart.get_total_weight_kg()
    
    delivery_fee = cart.get_delivery_fee(zone)
    subtotal = cart.get_subtotal()
    discount = cart.get_discount()
    total = cart.get_total_price(zone)
    
    return JsonResponse({
        'success': True,
        'zone': zone,
        'total_weight_grams': weight_grams,
        'total_weight_kg': weight_kg,
        'billing_weight_kg': cart.get_billing_weight_kg(),
        'delivery_fee': float(delivery_fee),
        'subtotal': float(subtotal),
        'discount': float(discount),
        'total': float(total),
        'free_delivery_unlocked': cart.is_free_delivery(),
        'items_needed_for_free_delivery': cart.items_needed_for_free_delivery(),
        'offer_info': _get_promo_payload(),
    })


@require_POST
def apply_coupon_ajax(request):
    cart = Cart(request)
    try:
        data = {}
        if request.body:
            try:
                data = json.loads(request.body)
            except Exception:
                pass
        if not data:
            data = request.POST
        code = (data.get('coupon_code') or '').strip()
        zone = data.get('zone', 'INSIDE_DHAKA')
        customer_phone = (data.get('customer_phone') or '').strip()
        success, message, coupon_discount = cart.apply_coupon(code, customer_phone=customer_phone)
        
        delivery_fee = float(cart.get_delivery_fee(zone))
        subtotal = float(cart.get_subtotal())
        discount = float(cart.get_discount())
        grand_total = float(cart.get_total_price(zone))

        return JsonResponse({
            'success': success,
            'message': message,
            'coupon_code': cart.get_coupon_code(),
            'coupon_discount': float(cart.get_coupon_discount()),
            'bundle_discount': float(cart.get_bundle_discount()),
            'cart_discount': discount,
            'cart_subtotal': subtotal,
            'delivery_fee': delivery_fee,
            'grand_total': grand_total,
            'free_delivery_unlocked': cart.is_free_delivery(),
            'offer_info': _get_promo_payload(),
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=200)


@require_POST
def remove_coupon_ajax(request):
    cart = Cart(request)
    try:
        data = {}
        if request.body:
            try:
                data = json.loads(request.body)
            except Exception:
                pass
        if not data:
            data = request.POST
        zone = data.get('zone', 'INSIDE_DHAKA')
        cart.remove_coupon()

        delivery_fee = float(cart.get_delivery_fee(zone))
        subtotal = float(cart.get_subtotal())
        discount = float(cart.get_discount())
        grand_total = float(cart.get_total_price(zone))

        return JsonResponse({
            'success': True,
            'message': 'Coupon removed.',
            'coupon_code': '',
            'coupon_discount': 0.0,
            'bundle_discount': float(cart.get_bundle_discount()),
            'cart_discount': discount,
            'cart_subtotal': subtotal,
            'delivery_fee': delivery_fee,
            'grand_total': grand_total,
            'free_delivery_unlocked': cart.is_free_delivery(),
            'offer_info': _get_promo_payload(),
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)}, status=200)


def checkout(request):
    cart = Cart(request)
    if len(cart) == 0:
        messages.warning(request, 'Your cart is empty. Pick some crunch first!')
        return redirect('store:cart_view')

    total_weight_grams = cart.get_total_weight_grams()
    total_weight_kg = cart.get_total_weight_kg()
    billing_weight_kg = cart.get_billing_weight_kg()

    if request.method == 'POST':
        # 1. Anti-Fraud & Security Verification (Honeypot, Blacklist, Rate Limiting)
        from store.security import check_rate_limit_and_blacklist, verify_cloudflare_turnstile, record_successful_order_rate
        
        submitted_phone = request.POST.get('customer_phone', '').strip()
        is_allowed, sec_err = check_rate_limit_and_blacklist(request, submitted_phone)
        if not is_allowed:
            messages.error(request, sec_err)
            return redirect('store:checkout')

        # 2. Cloudflare Turnstile Bot Protection (Smart Non-blocking)
        is_turnstile_valid, cf_err = verify_cloudflare_turnstile(request)
        if not is_turnstile_valid:
            messages.error(request, cf_err)
            return redirect('store:checkout')

        form = CheckoutForm(request.POST)
        if form.is_valid():
            blocked_items = []
            exceeded_items = []
            qty_by_pid = {}
            prod_by_pid = {}
            for item in cart:
                prod = item['product']
                prod_by_pid[prod.id] = prod
                qty_by_pid[prod.id] = qty_by_pid.get(prod.id, 0) + int(item['quantity'])

            for pid, total_qty in qty_by_pid.items():
                prod = prod_by_pid[pid]
                if prod.is_stock_out_blocked:
                    blocked_items.append(prod.name)
                    cart.clamp_product_quantity(prod.id, 0)
                elif not prod.allow_preorder and total_qty > prod.stock_count:
                    exceeded_items.append(f'"{prod.name}" (only {prod.stock_count} left)')
                    cart.clamp_product_quantity(prod.id, prod.stock_count)

            if blocked_items or exceeded_items:
                err_parts = []
                if blocked_items:
                    err_parts.append(f'Removed out-of-stock item(s) from your cart: {", ".join(blocked_items)}.')
                if exceeded_items:
                    err_parts.append(
                        f'Cart quantity adjusted to match available stock for: {", ".join(exceeded_items)}. '
                        f'Please review your cart and confirm again.'
                    )
                messages.error(request, 'Sorry! ' + ' '.join(err_parts))
                return redirect('store:cart_view')
            order = form.save(commit=False)

            # Enforce per-customer & previous-customers-only coupon rules at checkout
            active_coupon = cart.get_coupon()
            if active_coupon:
                cust_ok, cust_err = active_coupon.validate_for_customer(order.customer_phone)
                if not cust_ok:
                    cart.remove_coupon()
                    messages.error(request, cust_err)
                    return redirect('store:checkout')

            promo = PromotionSetting.get_settings()
            subtotal = cart.get_subtotal()
            bundle_coupon_discount = cart.get_discount()
            advance_discount = promo.calculate_advance_payment_discount(subtotal, order.payment_method)
            discount = min(subtotal, bundle_coupon_discount + advance_discount)
            submitted_city = (form.cleaned_data.get('delivery_city') or '').strip()
            submitted_zone = form.cleaned_data.get('delivery_zone') or 'INSIDE_DHAKA'
            if submitted_city and submitted_city.lower() not in ('dhaka', 'ঢাকা'):
                delivery_zone = 'OUTSIDE_DHAKA'
            else:
                delivery_zone = submitted_zone
            order.delivery_zone = delivery_zone
            delivery_fee = cart.get_delivery_fee(delivery_zone)
            total = max(Decimal('0.00'), subtotal - discount + delivery_fee)
            
            order.subtotal = subtotal
            order.discount_amount = discount
            order.delivery_fee = delivery_fee
            order.total_amount = total
            order.coupon_code = cart.get_coupon_code() or None

            # Populate Ad & UTM Attribution (from POST hidden inputs or session fallback)
            def _pick_attr(post_key, sess_key, max_len=255):
                val = (request.POST.get(post_key) or request.session.get(sess_key) or '').strip()
                return val[:max_len]

            order.utm_source = _pick_attr('utm_source', 'pkp_utm_source', 100)
            order.utm_medium = _pick_attr('utm_medium', 'pkp_utm_medium', 100)
            order.utm_campaign = _pick_attr('utm_campaign', 'pkp_utm_campaign', 255)
            order.utm_content = _pick_attr('utm_content', 'pkp_utm_content', 255)
            order.utm_term = _pick_attr('utm_term', 'pkp_utm_term', 255)
            order.meta_ad_id = _pick_attr('meta_ad_id', 'pkp_meta_ad_id', 100)
            order.meta_adset_id = _pick_attr('meta_adset_id', 'pkp_meta_adset_id', 100)
            order.meta_campaign_id = _pick_attr('meta_campaign_id', 'pkp_meta_campaign_id', 100)

            raw_fbclid = _pick_attr('meta_fbclid', 'meta_fbclid', 255)
            if not raw_fbclid:
                raw_fbc = (request.POST.get('meta_fbc') or request.COOKIES.get('_fbc') or request.session.get('meta_fbc') or '').strip()
                if raw_fbc.startswith('fb.') and raw_fbc.count('.') >= 3:
                    raw_fbclid = raw_fbc.split('.', 3)[3][:255]
            order.meta_fbclid = raw_fbclid

            order.landing_url = _pick_attr('landing_url', 'pkp_landing_url', 1000)
            order.referrer_url = _pick_attr('referrer_url', 'pkp_referrer_url', 1000)

            ua_str = (request.META.get('HTTP_USER_AGENT') or '').strip()
            src_lower = order.utm_source.lower()
            ref_lower = order.referrer_url.lower()
            is_paid_click = bool(
                order.meta_fbclid or order.meta_ad_id or order.meta_campaign_id
                or order.utm_campaign or order.utm_content
                or order.utm_medium.lower() in ('cpc', 'paid', 'ads', 'paid_social', 'ppc', 'cpa')
            )
            if is_paid_click and ('ig' in src_lower or 'instagram' in src_lower or 'Instagram' in ua_str):
                order.traffic_source = 'Instagram Ads'
            elif is_paid_click and ('google' in src_lower or 'gclid' in order.landing_url.lower()):
                order.traffic_source = 'Google Ads'
            elif is_paid_click and ('tiktok' in src_lower or 'ttclid' in order.landing_url.lower()):
                order.traffic_source = 'TikTok Ads'
            elif is_paid_click:
                order.traffic_source = 'Facebook / Meta Ads'
            elif any(x in ua_str for x in ('FBAN', 'FBAV', 'FB_IAB', 'FBIOS')) or 'facebook.com' in ref_lower:
                order.traffic_source = 'Facebook (App / Organic)'
            elif 'Instagram' in ua_str or 'instagram.com' in ref_lower:
                order.traffic_source = 'Instagram (App / Organic)'
            elif 'WhatsApp' in ua_str or 'wa.me' in ref_lower:
                order.traffic_source = 'WhatsApp'
            elif 'google.' in ref_lower:
                order.traffic_source = 'Google Search'
            else:
                order.traffic_source = 'Direct / Website'
            
            # Payment status determination
            if order.payment_method == 'COD':
                order.payment_status = 'UNPAID'
            else:
                order.payment_status = 'PENDING_VERIFICATION'
                
            order.save()

            # Record coupon redemption
            coupon = cart.get_coupon()
            if coupon:
                coupon.used_count += 1
                coupon.save(update_fields=['used_count'])

            # Record customer's Meta Match Keys (fbp, fbc, mobile User-Agent, real IP) at checkout
            # Saved persistently until admin verifies & accepts the order, guaranteeing high EMQ without fake data
            from store.meta_capi import record_order_tracking_keys
            record_order_tracking_keys(order, request)

            # Create Order Items (Stock will be deducted when admin accepts/confirms order)
            for item in cart:
                product = item['product']
                qty = item['quantity']
                current_unit_price = product.price_bdt

                OrderItem.objects.create(
                    order=order,
                    product=product,
                    product_name=item.get('name', product.name),
                    jar_weight_grams=product.jar_weight_grams,
                    unit_price=current_unit_price,
                    quantity=qty,
                    total_price=current_unit_price * qty
                )

            # Record order attempt for rate limiting
            record_successful_order_rate(request, order.customer_phone)

            # Authorize current session to view full receipt for this order
            request.session['last_placed_order_number'] = order.order_number

            # Store normalized customer data in session for Meta Pixel Manual Advanced Matching
            raw_ph = ''.join(c for c in (order.customer_phone or '') if c.isdigit())
            if raw_ph.startswith('01') and len(raw_ph) == 11:
                raw_ph = '88' + raw_ph
            name_parts = (order.customer_name or '').strip().split()
            request.session['meta_advanced_matching'] = {
                'em': (order.customer_email or '').strip().lower(),
                'ph': raw_ph,
                'fn': name_parts[0].lower() if name_parts else '',
                'ln': ' '.join(name_parts[1:]).lower() if len(name_parts) > 1 else '',
                'ct': (order.delivery_city or 'dhaka').strip().lower(),
                'country': 'bd',
                'external_id': order.order_number,
            }

            # Clear cart session
            cart.clear()

            # Send immediate Order Placed SMS to customer mobile
            try:
                from dashboard.sms_service import send_order_status_sms
                send_order_status_sms(order, 'PENDING', old_status=None)
            except Exception as _sms_err:
                print(f"Order placed SMS failed: {_sms_err}")
            
            # Trigger instant non-blocking DB backup (Server + Google Drive + Email)
            try:
                from store.order_backup import trigger_instant_order_backup
                trigger_instant_order_backup(order)
            except Exception as _bk_err:
                print(f"Instant order backup trigger failed: {_bk_err}")

            messages.success(request, f"Order #{order.order_number} confirmed successfully!")
            return redirect('store:order_success', order_number=order.order_number)
        else:
            first_field_err = None
            for field_errs in form.errors.values():
                if field_errs:
                    first_field_err = field_errs[0]
                    break
            messages.error(request, first_field_err or 'Please verify your contact and delivery address details.')
    else:
        form = CheckoutForm(initial={'delivery_zone': 'INSIDE_DHAKA', 'payment_method': 'COD'})

    selected_zone = request.GET.get('zone', 'INSIDE_DHAKA')
    delivery_fee_inside = cart.get_delivery_fee('INSIDE_DHAKA')
    delivery_fee_outside = cart.get_delivery_fee('OUTSIDE_DHAKA')
    
    delivery_fee = delivery_fee_inside if selected_zone == 'INSIDE_DHAKA' else delivery_fee_outside
    subtotal = cart.get_subtotal()
    discount = cart.get_discount()
    total = cart.get_total_price(selected_zone)

    import uuid as _uuid, time as _time
    meta_ic_event_id = f"ic_{int(_time.time())}_{_uuid.uuid4().hex[:8]}"
    if request.method == 'GET' and float(subtotal or 0) > 0:
        try:
            from .meta_capi import send_meta_funnel_event_capi
            ic_ids = [str(item['product'].catalog_id or f"JAR-{item['product'].id}") for item in cart if item.get('product')]
            if ic_ids:
                send_meta_funnel_event_capi(
                    request,
                    'InitiateCheckout',
                    meta_ic_event_id,
                    {
                        'content_name': 'Pickle Order Checkout',
                        'content_ids': ic_ids,
                        'content_type': 'product',
                        'value': float(subtotal),
                        'currency': 'BDT',
                        'num_items': len(cart) or 1,
                    },
                )
        except Exception:
            pass

    context = {
        'meta_ic_event_id': meta_ic_event_id,
        'cart': cart,
        'form': form,
        'cart_subtotal': subtotal,
        'cart_discount': discount,
        'cart_bundle_discount': cart.get_bundle_discount(),
        'cart_coupon_discount': cart.get_coupon_discount(),
        'applied_coupon_code': cart.get_coupon_code(),
        'cart_total_items': len(cart),
        'total_weight_grams': total_weight_grams,
        'total_weight_kg': total_weight_kg,
        'billing_weight_kg': billing_weight_kg,
        'delivery_fee': delivery_fee,
        'cart_delivery_fee': delivery_fee,
        'delivery_fee_inside': delivery_fee_inside,
        'delivery_fee_outside': delivery_fee_outside,
        'grand_total': total,
        'total_amount': total,
        'free_delivery_unlocked': cart.is_free_delivery(),
        'items_needed_for_free_delivery': cart.items_needed_for_free_delivery(),
    }
    return render(request, 'store/checkout.html', context)


def order_success(request, order_number):
    order = get_object_or_404(Order, order_number=order_number)
    # Prevent strangers from enumerating /order/success/PKP-00001/ to view unmasked customer PII
    is_owner_session = (request.session.get('last_placed_order_number') == order.order_number)
    is_staff = request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser)
    if not is_owner_session and not is_staff:
        return redirect(f"{reverse('store:order_track')}?q={order.order_number}")
    return render(request, 'store/order_success.html', {'order': order})


def _mask_customer_name(name: str) -> str:
    """Masks customer name for public order tracking privacy (e.g. 'Tanvir Ahmed' -> 'Tan*** A***')."""
    raw = (name or '').strip()
    if not raw:
        return 'Valued Customer'
    parts = raw.split()
    masked_parts = []
    for idx, part in enumerate(parts):
        if idx == 0:
            visible = part[:3] if len(part) > 3 else part[:1]
            masked_parts.append(f"{visible}***")
        else:
            masked_parts.append(f"{part[:1]}***")
    return ' '.join(masked_parts)


def _mask_delivery_address(address: str, city: str) -> str:
    """Masks street/house address on public tracking page while preserving city."""
    raw_addr = (address or '').strip()
    raw_city = (city or '').strip()
    if not raw_addr:
        return raw_city or 'Bangladesh'
    visible_prefix = raw_addr[:4] if len(raw_addr) > 4 else raw_addr[:2]
    if raw_city:
        return f"{visible_prefix}••••••, {raw_city}"
    return f"{visible_prefix}••••••"


def order_track(request):
    order = None
    query = request.GET.get('q', '').strip()
    masked_name = ''
    masked_address = ''
    
    if query:
        import re
        clean_q = query.lstrip('#').strip()
        digits_only = ''.join(c for c in clean_q if c.isdigit())

        # Match exact Order ID (e.g. PKP-00001) or exact Courier Consignment/Tracking Code
        is_exact_order_id = bool(re.match(r'^PKP-\d{4,6}$', clean_q, re.IGNORECASE))
        # Match full Bangladeshi phone number (10 or 11 digits)
        is_valid_full_phone = len(digits_only) >= 10 and clean_q.replace('+', '').replace('-', '').replace(' ', '').isdigit()
        # Match courier tracking / consignment code (minimum 5 alphanumeric chars, not just 1-3 digits)
        is_tracking_code = len(clean_q) >= 5 and not is_valid_full_phone and not is_exact_order_id

        if is_exact_order_id:
            order = Order.objects.filter(order_number__iexact=clean_q).first()
        elif is_valid_full_phone:
            last_10 = digits_only[-10:]
            order = Order.objects.filter(customer_phone__endswith=last_10).order_by('-created_at').first()
        elif is_tracking_code:
            order = Order.objects.filter(
                Q(steadfast_tracking_code__iexact=clean_q) |
                Q(steadfast_consignment_id__iexact=clean_q) |
                Q(pathao_tracking_code__iexact=clean_q) |
                Q(pathao_consignment_id__iexact=clean_q)
            ).first()
        else:
            messages.error(
                request,
                'Please enter a complete Order ID (e.g. PKP-00001), full 11-digit mobile number, or Courier Tracking Code.'
            )
            return render(request, 'store/order_track.html', {'order': None, 'query': query})
        
        if order:
            try:
                order.sync_courier_status()
                order.refresh_from_db()
            except Exception:
                pass
            masked_name = _mask_customer_name(order.customer_name)
            masked_address = _mask_delivery_address(order.delivery_address, order.delivery_city)
        else:
            messages.error(request, f'No order found matching "{query}". Please verify your full Order ID (e.g. PKP-00001), 11-digit Phone number, or Courier Tracking Code.')

    return render(request, 'store/order_track.html', {
        'order': order,
        'query': query,
        'masked_name': masked_name,
        'masked_address': masked_address,
    })


def about_story(request):
    return render(request, 'store/about_faq.html')


def policies_view(request):
    """
    Renders customer satisfaction, damage replacement, delivery and problem resolution policy.
    """
    return render(request, 'store/policies.html')


def sitemap_xml(request):
    """
    Dynamically generates a standard XML Sitemap for search engines like Google, Bing, etc.
    Includes homepage, product pages, category pages, static content with lastmod and priorities.
    """
    host = request.get_host()
    # Force HTTPS for all production/live traffic
    if settings.DEBUG and ('127.0.0.1' in host or 'localhost' in host):
        domain = f"{request.scheme}://{host}"
    else:
        domain = f"https://{host}"
    
    # 1. Main / Static pages
    urls = [
        {
            'loc': domain + reverse('store:index'),
            'changefreq': 'daily',
            'priority': '1.0',
            'lastmod': timezone.now().strftime('%Y-%m-%d'),
        },
        {
            'loc': domain + reverse('store:about_story'),
            'changefreq': 'monthly',
            'priority': '0.7',
            'lastmod': timezone.now().strftime('%Y-%m-%d'),
        },
        {
            'loc': domain + reverse('store:policies'),
            'changefreq': 'monthly',
            'priority': '0.7',
            'lastmod': timezone.now().strftime('%Y-%m-%d'),
        },
        {
            'loc': domain + reverse('store:order_track'),
            'changefreq': 'monthly',
            'priority': '0.5',
            'lastmod': timezone.now().strftime('%Y-%m-%d'),
        },
    ]

    # 2. Category list / filter URLs
    categories = Category.objects.all()
    for cat in categories:
        urls.append({
            'loc': f"{domain}/?category={cat.slug}",
            'changefreq': 'weekly',
            'priority': '0.8',
            'lastmod': timezone.now().strftime('%Y-%m-%d'),
        })

    # 3. Dynamic Product detail pages (only visible store products)
    products = Product.objects.filter(is_in_stock=True).order_by('-updated_at')
    for product in products:
        lastmod = product.updated_at.strftime('%Y-%m-%d') if product.updated_at else timezone.now().strftime('%Y-%m-%d')
        urls.append({
            'loc': domain + reverse('store:product_detail', kwargs={'slug': product.slug}),
            'changefreq': 'daily',
            'priority': '0.9',
            'lastmod': lastmod,
        })

    # Generate XML output
    xml_output = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    ]
    for url in urls:
        xml_output.append('  <url>')
        xml_output.append(f'    <loc>{url["loc"]}</loc>')
        if 'lastmod' in url and url['lastmod']:
            xml_output.append(f'    <lastmod>{url["lastmod"]}</lastmod>')
        if 'changefreq' in url and url['changefreq']:
            xml_output.append(f'    <changefreq>{url["changefreq"]}</changefreq>')
        if 'priority' in url and url['priority']:
            xml_output.append(f'    <priority>{url["priority"]}</priority>')
        xml_output.append('  </url>')
    xml_output.append('</urlset>')

    return HttpResponse('\n'.join(xml_output), content_type='application/xml')


def robots_txt(request):
    """
    Dynamically generates robots.txt for search engine crawlers with a pointer to sitemap.xml.
    """
    host = request.get_host()
    # Force HTTPS for all production/live traffic
    if settings.DEBUG and ('127.0.0.1' in host or 'localhost' in host):
        domain = f"{request.scheme}://{host}"
    else:
        domain = f"https://{host}"
    content = f"""User-agent: *
Disallow: /admin/
Disallow: /dashboard/
Disallow: /cart/
Disallow: /checkout/
Disallow: /order/

Sitemap: {domain}/sitemap.xml
"""
    return HttpResponse(content.strip() + '\n', content_type='text/plain')


def custom_404_view(request, exception=None):
    """
    Custom 404 Page Not Found error handler.
    """
    return render(request, '404.html', status=404)


def custom_500_view(request):
    """
    Custom 500 Internal Server Error handler with resilient emergency fallback.
    """
    try:
        return render(request, '500.html', status=500)
    except Exception:
        return HttpResponseServerError(
            """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>500 - Server Error | Pickpickles</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #092d18; color: #ffffff; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; padding: 20px; text-align: center; }
        .card { background: rgba(255, 255, 255, 0.08); border: 1px solid rgba(255, 255, 255, 0.15); border-radius: 24px; padding: 40px; max-width: 480px; box-shadow: 0 20px 40px rgba(0,0,0,0.3); }
        h1 { color: #86efac; font-size: 2.2rem; margin: 15px 0 10px; }
        p { color: #d1d5db; line-height: 1.6; font-size: 1rem; margin-bottom: 25px; }
        .btn { display: inline-block; background: #16a34a; color: #fff; text-decoration: none; padding: 12px 28px; border-radius: 12px; font-weight: 700; transition: background 0.2s; }
        .btn:hover { background: #15803d; }
    </style>
</head>
<body>
    <div class="card">
        <div style="font-size: 3.5rem;">🥒💥</div>
        <h1>500 - Server Error</h1>
        <p>Our pickle kitchen hit an unexpected snag! Please refresh the page or head back to the home page.</p>
        <a href="/" class="btn">Return to Home</a>
    </div>
</body>
</html>""",
            content_type="text/html"
        )


@csrf_exempt
def pathao_webhook(request):
    """
    Pathao Courier Webhook Endpoint.
    Receives instant parcel status updates from Pathao.
    Protected by webhook secret verification, consignment ID matching, and live API verification.
    """
    import hmac
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Only POST method is accepted'}, status=405)

    # 1. Verify Webhook Secret if configured in settings/.env
    webhook_secret = getattr(settings, 'PATHAO_WEBHOOK_SECRET', '').strip()
    if webhook_secret:
        provided_secret = (
            request.headers.get('X-PATHAO-Signature') or
            request.headers.get('X-Webhook-Secret') or
            request.headers.get('Authorization', '').replace('Bearer ', '')
        ).strip()
        if not provided_secret or not hmac.compare_digest(provided_secret, webhook_secret):
            return JsonResponse({'status': 'error', 'message': 'Unauthorized webhook signature'}, status=403)
    
    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST.dict()

    consignment_id = str(data.get('consignment_id') or '').strip()
    merchant_order_id = str(data.get('merchant_order_id') or '').strip()
    raw_status = str(data.get('order_status') or data.get('delivery_status') or data.get('event') or '').strip()

    # 2. Require consignment_id (prevent spoofing by guessing sequential PKP-00001 order numbers)
    if not consignment_id:
        return JsonResponse({'status': 'error', 'message': 'Valid consignment_id is required'}, status=400)

    order = Order.all_objects.filter(pathao_consignment_id=consignment_id).first()
    if not order and merchant_order_id:
        # Only match by merchant_order_id if its pathao_consignment_id matches
        order = Order.all_objects.filter(
            order_number=merchant_order_id,
            pathao_consignment_id=consignment_id
        ).first()

    if not order:
        return JsonResponse({'status': 'error', 'message': 'Matching dispatched order not found'}, status=404)

    # 3. Cross-verify status directly with Pathao API when configured, fallback to verified consignment payload
    verified_status = order.sync_pathao_status()
    effective_raw_status = verified_status or raw_status

    if effective_raw_status:
        order.pathao_order_status = effective_raw_status
        clean = effective_raw_status.lower().replace('-', '_').replace(' ', '_')
        
        status_map = {
            'pending': 'PENDING',
            'created': 'PENDING',
            'draft': 'PENDING',
            'pickup_requested': 'PENDING',
            'pickup_assigned': 'CONFIRMED',
            'assigned_for_pickup': 'CONFIRMED',
            'picked_up': 'PACKING',
            'received_at_hub': 'PACKING',
            'in_transit': 'OUT_FOR_DELIVERY',
            'sent_to_hub': 'OUT_FOR_DELIVERY',
            'out_for_delivery': 'OUT_FOR_DELIVERY',
            'assigned_for_delivery': 'OUT_FOR_DELIVERY',
            'delivered': 'DELIVERED',
            'partial_delivery': 'DELIVERED',
            'returned': 'CANCELLED',
            'return_in_progress': 'CANCELLED',
            'cancelled': 'CANCELLED',
            'delivery_failed': 'CANCELLED',
        }
        
        old_status = order.order_status
        if clean in status_map:
            mapped = status_map[clean]
            order.order_status = mapped
            if mapped == 'DELIVERED' and order.payment_status == 'UNPAID':
                order.payment_status = 'PAID'

        order.save(update_fields=['pathao_order_status', 'order_status', 'payment_status'])

        if clean in status_map and status_map[clean] != old_status:
            from dashboard.views import adjust_inventory_for_order_status_change
            adjust_inventory_for_order_status_change(order, old_status, status_map[clean])
        
    return JsonResponse({
        'status': 'success',
        'order_number': order.order_number,
        'order_status': order.order_status,
        'payment_status': order.payment_status,
        'pathao_order_status': order.pathao_order_status,
    })


@csrf_exempt
def steadfast_webhook(request):
    """
    Steadfast Courier Webhook / Callback Endpoint.
    Receives instant parcel status updates from Steadfast Courier.
    Protected by webhook secret verification, consignment/tracking matching, and live API verification.
    Endpoint: POST /api/steadfast/webhook/
    """
    import hmac
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Only POST method is accepted'}, status=405)

    # 1. Verify Webhook Secret if configured in settings/.env
    webhook_secret = getattr(settings, 'STEADFAST_WEBHOOK_SECRET', '').strip()
    if webhook_secret:
        provided_secret = (
            request.headers.get('X-Steadfast-Signature') or
            request.headers.get('X-Webhook-Secret') or
            request.headers.get('Authorization', '').replace('Bearer ', '')
        ).strip()
        if not provided_secret or not hmac.compare_digest(provided_secret, webhook_secret):
            return JsonResponse({'status': 'error', 'message': 'Unauthorized webhook signature'}, status=403)

    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST.dict()

    consignment_id = str(data.get('consignment_id') or '').strip()
    invoice = str(data.get('invoice') or data.get('order_number') or data.get('merchant_order_id') or '').strip()
    tracking_code = str(data.get('tracking_code') or '').strip()
    raw_status = str(data.get('status') or data.get('delivery_status') or data.get('event') or '').strip()

    # 2. Require unguessable consignment_id or tracking_code (do not allow invoice-only spoofing)
    if not consignment_id and not tracking_code:
        return JsonResponse({'status': 'error', 'message': 'consignment_id or tracking_code required'}, status=400)

    order = None
    if consignment_id:
        order = Order.all_objects.filter(steadfast_consignment_id=consignment_id).first()
    if not order and tracking_code:
        order = Order.all_objects.filter(steadfast_tracking_code=tracking_code).first()

    if not order:
        return JsonResponse({'status': 'error', 'message': 'Matching dispatched order not found'}, status=404)

    # Verify invoice matches if provided
    if invoice and order.order_number.lower() != invoice.lower():
        return JsonResponse({'status': 'error', 'message': 'Order invoice mismatch'}, status=400)

    # 3. Cross-verify status with Steadfast API if configured, otherwise save status from verified consignment
    verified_status = order.sync_steadfast_status()
    if not verified_status and raw_status:
        order.steadfast_order_status = raw_status
        order.save(update_fields=['steadfast_order_status'])

    return JsonResponse({
        'status': 'success',
        'order_number': order.order_number,
        'order_status': order.order_status,
        'payment_status': order.payment_status,
        'steadfast_order_status': order.steadfast_order_status,
    })


def courier_live_status_ajax(request, order_number):
    """
    AJAX endpoint to query live courier tracking status directly from Steadfast / Pathao API.
    Used by the Track Order page modal and interactive widgets.
    """
    clean_val = str(order_number or '').strip()
    order = Order.all_objects.filter(
        Q(order_number__iexact=clean_val) |
        Q(steadfast_tracking_code__iexact=clean_val) |
        Q(steadfast_consignment_id__iexact=clean_val) |
        Q(pathao_tracking_code__iexact=clean_val) |
        Q(pathao_consignment_id__iexact=clean_val)
    ).first()

    if not order:
        return JsonResponse({'success': False, 'message': 'Order not found'}, status=404)

    # Sync live from courier
    try:
        order.sync_courier_status()
        order.refresh_from_db()
    except Exception:
        pass

    return JsonResponse({
        'success': True,
        'order_number': order.order_number,
        'courier_name': order.active_courier_name,
        'courier_provider': order.active_courier,
        'consignment_id': order.active_consignment_id or '',
        'tracking_code': order.active_tracking_code or '',
        'raw_status': order.active_courier_status or 'in_review',
        'status_display': order.active_courier_status_display,
        'status_badge_class': order.active_courier_status_badge_class,
        'customer_name': _mask_customer_name(order.customer_name),
        'destination': _mask_delivery_address(order.delivery_address, order.delivery_city),
        'total_amount': str(order.total_amount),
        'payment_status': order.get_payment_status_display(),
        'active_tracking_url': order.active_tracking_url or 'https://steadfast.com.bd/tracking',
    })


def meta_catalog_csv(request):
    """
    Live dynamic CSV product feed for Meta Commerce Manager Catalog (ID 1458658886112376).
    Enables scheduled automated daily feed syncing from Meta Commerce Manager.
    Always reflects real-time prices, stock status, and matching Content IDs (PKP-{id}).
    """
    import csv
    from django.http import HttpResponse

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'inline; filename="meta_products_catalog.csv"'

    fields = [
        'id', 'title', 'description', 'availability', 'condition',
        'price', 'link', 'image_link', 'brand', 'google_product_category',
        'fb_product_category', 'product_type', 'inventory', 'sale_price', 'weight'
    ]

    base_url = 'https://pickpickles.xyz'
    writer = csv.DictWriter(response, fieldnames=fields)
    writer.writeheader()

    products = Product.objects.filter(is_in_stock=True).order_by('id')
    for p in products:
        raw_img = p.primary_image_url.split('?')[0] if p.primary_image_url else ''
        if raw_img.startswith('/'):
            image_link = f'{base_url}{raw_img}'
        elif raw_img.startswith('http'):
            image_link = raw_img
        else:
            image_link = f'{base_url}/media/{raw_img}'

        product_link = f'{base_url}/product/{p.slug}/'
        avail = 'in stock' if (p.is_in_stock and p.stock_count > 0) else ('preorder' if p.is_preorder_mode else 'out of stock')
        price_val = f'{p.price_bdt:.2f} BDT'
        title = f'{p.name} ({p.jar_weight_grams}g)'
        cat_name = p.category.name if p.category else 'Pickles'
        weight_str = f'{p.jar_weight_grams} g'

        writer.writerow({
            'id': p.catalog_id,
            'title': title,
            'description': p.description.strip(),
            'availability': avail,
            'condition': 'new',
            'price': price_val,
            'link': product_link,
            'image_link': image_link,
            'brand': 'Pickpickles',
            'google_product_category': 'Food, Beverages & Tobacco > Food Items > Condiments & Sauces > Pickles & Relishes',
            'fb_product_category': 'food & beverages > food > condiments & sauces',
            'product_type': cat_name,
            'inventory': p.stock_count,
            'sale_price': price_val,
            'weight': weight_str
        })

    return response


@require_POST
def meta_view_content_capi_ajax(request):
    """
    Receives client-side _fbp / _fbc / visitor_id once fbevents.js initializes on first visit,
    persists them in session, and dispatches Server CAPI ViewContent with matching event_id.
    """
    try:
        data = json.loads(request.body.decode('utf-8') or '{}')
    except Exception:
        return JsonResponse({'ok': False}, status=400)

    product_id = data.get('product_id')
    event_id = (data.get('event_id') or '').strip()
    fbp = (data.get('fbp') or '').strip()
    fbc = (data.get('fbc') or '').strip()
    external_id = (data.get('external_id') or '').strip()
    source_url = (data.get('source_url') or '').strip()

    if not product_id or not event_id:
        return JsonResponse({'ok': False}, status=400)

    product = Product.objects.filter(id=product_id).first()
    if not product:
        return JsonResponse({'ok': False}, status=404)

    if fbp:
        request.session['meta_fbp'] = fbp
    if fbc:
        request.session['meta_fbc'] = fbc
    if external_id:
        request.session['visitor_id'] = external_id

    try:
        from .meta_capi import send_meta_view_content_capi
        send_meta_view_content_capi(
            request,
            product,
            event_id,
            override_fbp=fbp or None,
            override_fbc=fbc or None,
            override_external_id=external_id or None,
            override_source_url=source_url or None,
        )
    except Exception:
        pass

    return JsonResponse({'ok': True})


def custom_csrf_failure_view(request, reason=""):
    """
    Friendly CSRF failure handler so installed Mobile PWAs or bfcache-restored tabs
    never get stuck on a raw 403 Forbidden screen — refreshes the page with a new CSRF token.
    """
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in (request.headers.get('accept') or ''):
        return JsonResponse({'success': False, 'error': 'Session expired. Please refresh and try again.'}, status=403)
    messages.warning(request, 'সেশন রিফ্রেশ হয়েছে—অনুগ্রহ করে আবার চেষ্টা করুন।')
    return redirect(request.get_full_path() or 'store:index')
