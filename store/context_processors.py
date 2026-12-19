import os
import time
import hashlib
import json
from django.conf import settings
from django.core.cache import cache
from .cart import Cart
from .models import Category, PromotionSetting


def _get_dynamic_static_version():
    """
    Returns a cached content hash (MD5) of core static files (CSS & JS) so browsers
    fetch updated versions whenever code is changed without re-reading disk on every request.
    """
    cached_ver = cache.get('pkp_static_version')
    if cached_ver:
        return cached_ver
    try:
        hasher = hashlib.md5()
        found_any = False
        search_dirs = []
        
        for d in getattr(settings, 'STATICFILES_DIRS', []):
            search_dirs.append(str(d))
            
        sroot = getattr(settings, 'STATIC_ROOT', None)
        if sroot:
            search_dirs.append(str(sroot))
            
        bdir = getattr(settings, 'BASE_DIR', None)
        if bdir:
            search_dirs.append(os.path.join(str(bdir), 'static'))
            search_dirs.append(os.path.join(str(bdir), 'staticfiles'))

        for sdir in search_dirs:
            if not sdir or not os.path.exists(sdir):
                continue
            for fname in ['js/main.js', 'css/style.css']:
                fpath = os.path.join(sdir, fname)
                if os.path.isfile(fpath):
                    with open(fpath, 'rb') as f:
                        hasher.update(f.read())
                    found_any = True
                    
        if found_any:
            ver = hasher.hexdigest()[:10]
            cache.set('pkp_static_version', ver, 60)
            return ver
    except Exception:
        pass
    return str(int(time.time()))


def cart_context(request):
    static_version = _get_dynamic_static_version()
    meta_pixel_id = getattr(settings, 'META_PIXEL_ID', '') or os.environ.get('META_PIXEL_ID', '') or '2165451210680943'
    google_analytics_id = getattr(settings, 'GOOGLE_ANALYTICS_ID', '')
    cloudflare_turnstile_site_key = getattr(settings, 'CLOUDFLARE_TURNSTILE_SITE_KEY', '')
    
    trash_orders_count = 0
    pending_reviews_count = 0
    try:
        if hasattr(request, 'user') and request.user.is_authenticated and request.user.is_staff:
            from .models import Order, Review
            trash_orders_count = Order.trash_objects.count()
            pending_reviews_count = Review.objects.filter(is_approved=False).count()
    except Exception:
        trash_orders_count = 0
        pending_reviews_count = 0
        
    auto_whatsapp_url = None
    auto_whatsapp_order_number = None
    if hasattr(request, 'session') and 'auto_whatsapp_url' in request.session:
        auto_whatsapp_url = request.session.pop('auto_whatsapp_url', None)
        auto_whatsapp_order_number = request.session.pop('auto_whatsapp_order_number', None)

    meta_pixel_purchase_events_json = ''
    if hasattr(request, 'session') and 'meta_pixel_purchase_events' in request.session:
        try:
            raw_ev = request.session.pop('meta_pixel_purchase_events', None)
            if raw_ev:
                meta_pixel_purchase_events_json = json.dumps(raw_ev)
        except Exception:
            meta_pixel_purchase_events_json = ''

    # Meta Match Keys (fbp, fbc, fbclid) & Ad Attribution (UTM / Ad ID) capture
    meta_fbp = ''
    meta_fbc = ''
    try:
        if hasattr(request, 'session'):
            # 0. Capture UTM & Ad parameters on any landing page visit
            if hasattr(request, 'GET') and request.GET:
                attr_param_map = {
                    'utm_source': ('utm_source', 'source'),
                    'utm_medium': ('utm_medium', 'medium'),
                    'utm_campaign': ('utm_campaign', 'campaign'),
                    'utm_content': ('utm_content', 'ad_name', 'ad'),
                    'utm_term': ('utm_term', 'adset_name', 'adset'),
                    'meta_ad_id': ('ad_id', 'hsa_ad', 'fb_ad_id'),
                    'meta_adset_id': ('adset_id', 'hsa_grp', 'fb_adset_id'),
                    'meta_campaign_id': ('campaign_id', 'hsa_cam', 'fb_campaign_id'),
                }
                captured_any_attr = False
                for sess_key, query_keys in attr_param_map.items():
                    for qk in query_keys:
                        val = str(request.GET.get(qk) or '').strip()
                        if val:
                            request.session[f'pkp_{sess_key}'] = val[:250]
                            captured_any_attr = True
                            break
                if captured_any_attr or 'fbclid' in request.GET or 'gclid' in request.GET or 'ttclid' in request.GET:
                    try:
                        request.session['pkp_landing_url'] = request.get_full_path()[:1000]
                    except Exception:
                        pass

            # Capture initial external HTTP Referer once per session
            if hasattr(request, 'META') and not request.session.get('pkp_referrer_url'):
                raw_ref = str(request.META.get('HTTP_REFERER') or '').strip()
                host = str(request.get_host() or '').split(':')[0].lower()
                if raw_ref and (not host or host not in raw_ref.lower()):
                    request.session['pkp_referrer_url'] = raw_ref[:1000]

            # Capture initial landing URL if none recorded yet
            if not request.session.get('pkp_landing_url'):
                try:
                    path_Now = request.get_full_path()
                    if not path_Now.startswith(('/static/', '/media/', '/api/', '/dashboard/', '/admin/')):
                        request.session['pkp_landing_url'] = path_Now[:1000]
                except Exception:
                    pass

            # 1. Capture fbclid from GET query parameter (ad click arrival)
            if hasattr(request, 'GET') and 'fbclid' in request.GET:
                fbclid = str(request.GET.get('fbclid') or '').strip()
                if fbclid:
                    request.session['meta_fbclid'] = fbclid[:250]
                    meta_fbc = f"fb.1.{int(time.time())}.{fbclid}"
                    request.session['meta_fbc'] = meta_fbc

            # 2. Capture _fbc cookie if Meta Pixel has written it
            if hasattr(request, 'COOKIES') and '_fbc' in request.COOKIES:
                cookie_fbc = str(request.COOKIES.get('_fbc') or '').strip()
                if cookie_fbc:
                    meta_fbc = cookie_fbc
                    request.session['meta_fbc'] = cookie_fbc
            elif not meta_fbc and 'meta_fbc' in request.session:
                meta_fbc = request.session.get('meta_fbc', '')

            # 3. Capture _fbp cookie if Meta Pixel has written it
            if hasattr(request, 'COOKIES') and '_fbp' in request.COOKIES:
                cookie_fbp = str(request.COOKIES.get('_fbp') or '').strip()
                if cookie_fbp:
                    meta_fbp = cookie_fbp
                    request.session['meta_fbp'] = cookie_fbp
            elif 'meta_fbp' in request.session:
                meta_fbp = request.session.get('meta_fbp', '')
    except Exception:
        pass

    meta_adv = {'em': '', 'ph': '', 'fn': '', 'ln': '', 'ct': 'dhaka', 'country': 'bd', 'external_id': ''}
    try:
        if hasattr(request, 'session'):
            sess_adv = request.session.get('meta_advanced_matching')
            if isinstance(sess_adv, dict):
                for k in ('em', 'ph', 'fn', 'ln', 'ct', 'country', 'external_id'):
                    if sess_adv.get(k):
                        meta_adv[k] = str(sess_adv[k]).strip().lower()
            if not meta_adv['external_id']:
                ext_id = request.session.get('meta_external_id')
                if not ext_id:
                    import uuid
                    ext_id = f"pkp_{uuid.uuid4().hex[:12]}"
                    request.session['meta_external_id'] = ext_id
                meta_adv['external_id'] = ext_id
        if not meta_adv['ph'] and not (hasattr(request, 'session') and request.session.get('meta_ip_checked')):
            from .models import Order
            from .security import get_client_ip
            visitor_ip = get_client_ip(request)
            recent_order = Order.objects.filter(ip_address=visitor_ip).order_by('-created_at').first() if visitor_ip and visitor_ip not in ('127.0.0.1', '::1', 'localhost') else None
            if not recent_order:
                recent_order = Order.objects.order_by('-created_at').first() if getattr(request, 'user', None) and request.user.is_authenticated else None
            if hasattr(request, 'session'):
                request.session['meta_ip_checked'] = True
            if recent_order:
                raw_ph = ''.join(c for c in str(recent_order.customer_phone or '') if c.isdigit())
                if raw_ph.startswith('01') and len(raw_ph) == 11:
                    raw_ph = '88' + raw_ph
                elif len(raw_ph) == 10 and raw_ph.startswith('1'):
                    raw_ph = '880' + raw_ph
                meta_adv['ph'] = raw_ph
                if recent_order.customer_email:
                    meta_adv['em'] = recent_order.customer_email.strip().lower()
                if recent_order.customer_name:
                    nparts = recent_order.customer_name.strip().lower().split()
                    if nparts:
                        meta_adv['fn'] = nparts[0]
                    if len(nparts) > 1:
                        meta_adv['ln'] = ' '.join(nparts[1:])
                if recent_order.delivery_city:
                    meta_adv['ct'] = recent_order.delivery_city.strip().lower()
                if recent_order.order_number:
                    meta_adv['external_id'] = str(recent_order.order_number).strip()
    except Exception:
        pass

    can_delete = False
    can_edit = False
    can_dispatch = False
    strict_admin_only_delete = True
    strict_admin_only_edit = False
    strict_admin_only_dispatch = False
    try:
        user = getattr(request, 'user', None)
        if user and user.is_authenticated:
            if user.is_superuser:
                can_delete = True
                can_edit = True
                can_dispatch = True
            else:
                from dashboard.models import DashboardSecurityConfig
                cfg = DashboardSecurityConfig.get_config()
                strict_admin_only_delete = cfg.strict_admin_only_delete
                strict_admin_only_edit = cfg.strict_admin_only_edit
                strict_admin_only_dispatch = cfg.strict_admin_only_dispatch

                profile = getattr(user, 'security_profile', None)

                # Delete permission
                if not cfg.strict_admin_only_delete and cfg.allow_staff_delete_override:
                    if profile and profile.can_delete_records:
                        can_delete = True

                # Edit permission
                if not cfg.strict_admin_only_edit:
                    can_edit = profile.can_edit_records if profile else True

                # Dispatch permission
                if not cfg.strict_admin_only_dispatch:
                    can_dispatch = profile.can_dispatch_courier if profile else True
    except Exception:
        pass

    site_categories = cache.get('pkp_site_categories')
    if site_categories is None:
        site_categories = list(Category.objects.all())
        cache.set('pkp_site_categories', site_categories, 120)

    bkash_number = '01739804566'
    bkash_account_type = 'Personal'
    try:
        from dashboard.models import DashboardSecurityConfig
        sec_cfg = DashboardSecurityConfig.get_config()
        if getattr(sec_cfg, 'bkash_number', '').strip():
            bkash_number = sec_cfg.bkash_number.strip()
        if getattr(sec_cfg, 'bkash_account_type', '').strip():
            bkash_account_type = sec_cfg.bkash_account_type.strip()
    except Exception:
        pass

    base_context = {
        'site_categories': site_categories,
        'bkash_number': bkash_number,
        'bkash_account_type': bkash_account_type,
        'STATIC_VERSION': static_version,
        'META_PIXEL_ID': meta_pixel_id,
        'meta_adv': meta_adv,
        'meta_fbp': meta_fbp,
        'meta_fbc': meta_fbc,
        'GOOGLE_ANALYTICS_ID': google_analytics_id,
        'CLOUDFLARE_TURNSTILE_SITE_KEY': cloudflare_turnstile_site_key,
        'global_trash_count': trash_orders_count,
        'pending_reviews_count': pending_reviews_count,
        'auto_whatsapp_url': auto_whatsapp_url,
        'auto_whatsapp_order_number': auto_whatsapp_order_number,
        'meta_pixel_purchase_events_json': meta_pixel_purchase_events_json,
        'can_delete': can_delete,
        'can_edit': can_edit,
        'can_dispatch': can_dispatch,
        'strict_admin_only_delete': strict_admin_only_delete,
        'strict_admin_only_edit': strict_admin_only_edit,
        'strict_admin_only_dispatch': strict_admin_only_dispatch,
        'is_admin_user': bool(getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_superuser),
        'promo_settings': PromotionSetting.get_settings(),
    }

    try:
        promo = base_context.get('promo_settings') or PromotionSetting.get_settings()
        default_fee = float(promo.inside_dhaka_delivery_fee if promo else 80)
        if not hasattr(request, 'session'):
            return {
                'cart': [],
                'cart_total_items': 0,
                'cart_subtotal': 0,
                'cart_discount': 0,
                'cart_bundle_discount': 0,
                'cart_coupon_discount': 0,
                'applied_coupon_code': '',
                'cart_net_total': 0,
                'cart_grand_total': 0,
                'delivery_fee': default_fee,
                'free_delivery_unlocked': False,
                'items_needed_for_free_delivery': 0,
                **base_context,
            }
        cart = Cart(request)
        discount = cart.get_discount()
        delivery_fee = cart.get_delivery_fee('INSIDE_DHAKA')
        free_unlocked = cart.is_free_delivery()
        items_needed = cart.items_needed_for_free_delivery()
        coupon_code = cart.get_coupon_code()
        coupon_disc = cart.get_coupon_discount()
        bundle_disc = cart.get_bundle_discount()
        subtotal_val = cart.get_subtotal()
        cart_net_total = max(0, subtotal_val - discount)
        cart_grand_total = cart.get_total_price('INSIDE_DHAKA')
        return {
            'cart': cart,
            'cart_total_items': len(cart),
            'cart_subtotal': subtotal_val,
            'cart_discount': discount,
            'cart_bundle_discount': bundle_disc,
            'cart_coupon_discount': coupon_disc,
            'applied_coupon_code': coupon_code,
            'cart_net_total': cart_net_total,
            'cart_grand_total': cart_grand_total,
            'cart_delivery_fee': delivery_fee,
            'delivery_fee': delivery_fee,
            'free_delivery_unlocked': free_unlocked,
            'items_needed_for_free_delivery': items_needed,
            **base_context,
        }
    except Exception:
        promo = base_context.get('promo_settings')
        fallback_fee = float(promo.inside_dhaka_delivery_fee) if promo else 80
        return {
            'cart': [],
            'cart_total_items': 0,
            'cart_subtotal': 0,
            'cart_discount': 0,
            'cart_bundle_discount': 0,
            'cart_coupon_discount': 0,
            'applied_coupon_code': '',
            'cart_net_total': 0,
            'cart_grand_total': 0,
            'delivery_fee': fallback_fee,
            'free_delivery_unlocked': False,
            'items_needed_for_free_delivery': 0,
            **base_context,
        }
