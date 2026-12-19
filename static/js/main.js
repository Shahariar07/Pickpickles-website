/* =========================================================
   PICKPICKLES - Interactive JavaScript & AJAX Cart Engine
   ========================================================= */

function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

function getCsrfToken() {
    const metaTag = document.querySelector('meta[name="csrf-token"]');
    if (metaTag && metaTag.getAttribute('content')) {
        return metaTag.getAttribute('content');
    }
    const inputTag = document.querySelector('input[name=csrfmiddlewaretoken]');
    if (inputTag && inputTag.value) {
        return inputTag.value;
    }
    return getCookie('csrftoken') || '';
}

// Toggle Slide Drawer
function toggleCartDrawer(open) {
    if (open && (window.location.pathname.includes('/checkout/') || window.location.pathname.includes('/cart/'))) {
        return; // Distraction-free: suppress drawer popup on cart & checkout pages
    }
    const drawer = document.getElementById('cartDrawer');
    const backdrop = document.getElementById('cartDrawerBackdrop');
    if (!drawer || !backdrop) return;

    if (open) {
        dismissToast();
        drawer.classList.add('open');
        backdrop.classList.add('open');
        document.body.style.overflow = 'hidden';
        // Always sync with latest cart state when opening drawer
        syncCartDrawer();
        setTimeout(updateCartDrawerScrollHint, 60);
    } else {
        drawer.classList.remove('open');
        backdrop.classList.remove('open');
        document.body.style.overflow = '';
    }
}

function updateCartDrawerScrollHint() {
    const drawerItems = document.getElementById('cartDrawerItems');
    const hint = document.getElementById('cartDrawerScrollHint');
    if (!drawerItems || !hint) return;

    if (!drawerItems.dataset.scrollHintBound) {
        drawerItems.addEventListener('scroll', updateCartDrawerScrollHint, { passive: true });
        drawerItems.dataset.scrollHintBound = '1';
    }

    const hasMoreBelow = (drawerItems.scrollHeight - drawerItems.clientHeight > 12) &&
                         (drawerItems.scrollTop + drawerItems.clientHeight < drawerItems.scrollHeight - 16);
    hint.classList.toggle('hidden', !hasMoreBelow);
}

function scrollCartDrawerDown() {
    const drawerItems = document.getElementById('cartDrawerItems');
    if (!drawerItems) return;
    drawerItems.scrollBy({ top: 180, behavior: 'smooth' });
}

// Background Cart State Synchronizer (keeps Drawer & Badges 100% up-to-date without page refresh)
async function syncCartDrawer() {
    try {
        const response = await fetch('/cart/update-ajax/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCsrfToken(),
                'X-Requested-With': 'XMLHttpRequest'
            },
            body: JSON.stringify({ action: 'sync' })
        });
        if (response.ok) {
            const data = await response.json();
            if (data.success) {
                updateCartBadges(data.cart_total_items, data.cart_subtotal, data.offer_info);
                if (data.items) {
                    renderCartDrawer(data.items, data.cart_subtotal, data.cart_discount, data);
                }
            }
        }
    } catch (e) {
        // Fallback silently if offline or network hiccup
    }
}

let toastTimeout = null;
let inlineStockTimer = null;

function clearInlineStockError() {
    ['productInlineStockNotice', 'drawerInlineStockNotice', 'cartPageInlineStockNotice'].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.classList.add('hidden');
    });
    if (inlineStockTimer) {
        clearTimeout(inlineStockTimer);
        inlineStockTimer = null;
    }
}

function showInlineStockError(message) {
    const cleanMsg = String(message || '').trim();
    if (!cleanMsg) return;

    let shownInline = false;
    const drawer = document.getElementById('cartDrawer');
    const drawerOpen = drawer && !drawer.classList.contains('translate-x-full');

    const targetIds = drawerOpen
        ? ['drawerInlineStockNotice']
        : ['productInlineStockNotice', 'cartPageInlineStockNotice'];

    targetIds.forEach((id) => {
        const box = document.getElementById(id);
        if (box) {
            const txt = box.querySelector('.pkp-inline-stock-text');
            if (txt) txt.textContent = cleanMsg;
            box.classList.remove('hidden');
            shownInline = true;
        }
    });

    if (inlineStockTimer) clearTimeout(inlineStockTimer);
    inlineStockTimer = setTimeout(() => {
        clearInlineStockError();
    }, 5000);

    // Show top in-page toast pill ONLY when no inline error banner exists on the current view (e.g. homepage card grid)
    if (!shownInline) {
        showToast(cleanMsg, true);
    }
}

// Compact top pill notification (keeps bottom Checkout, Cart & WhatsApp bars 100% clear)
function showToast(message, isError = false) {
    let existing = document.getElementById('toastNotification');
    if (existing) {
        existing.remove();
        if (toastTimeout) clearTimeout(toastTimeout);
    }

    const drawer = document.getElementById('cartDrawer');
    if (!isError && drawer && drawer.classList.contains('open')) {
        return;
    }

    const path = window.location.pathname || '';
    const hideCheckoutCta = isError || path.includes('/cart/') || path.includes('/checkout/');

    const toast = document.createElement('div');
    toast.id = 'toastNotification';
    toast.setAttribute('role', isError ? 'alert' : 'status');
    if (isError) {
        toast.classList.add('is-error');
    }

    const iconWrap = document.createElement('span');
    iconWrap.className = 'pkp-toast-icon';
    iconWrap.innerHTML = isError
        ? '<i class="fa-solid fa-circle-exclamation"></i>'
        : '<i class="fa-solid fa-check"></i>';
    toast.appendChild(iconWrap);

    const msgSpan = document.createElement('span');
    msgSpan.className = 'pkp-toast-msg';
    msgSpan.textContent = String(message || '').trim();
    toast.appendChild(msgSpan);

    if (!hideCheckoutCta) {
        const ctaLink = document.createElement('a');
        ctaLink.href = '/checkout/';
        ctaLink.className = 'pkp-toast-cta';
        ctaLink.innerHTML = '<span>Checkout</span><i class="fa-solid fa-arrow-right" style="font-size:9px;"></i>';
        toast.appendChild(ctaLink);
    }

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'pkp-toast-close';
    closeBtn.setAttribute('aria-label', 'Close notification');
    closeBtn.innerHTML = '<i class="fa-solid fa-xmark"></i>';
    closeBtn.addEventListener('click', dismissToast);
    toast.appendChild(closeBtn);

    // Allow quick upward swipe on mobile to dismiss immediately
    let touchStartY = 0;
    toast.addEventListener('touchstart', (e) => {
        if (e.changedTouches && e.changedTouches[0]) {
            touchStartY = e.changedTouches[0].clientY;
        }
    }, { passive: true });
    toast.addEventListener('touchend', (e) => {
        if (e.changedTouches && e.changedTouches[0]) {
            if (e.changedTouches[0].clientY - touchStartY < -12) {
                dismissToast();
            }
        }
    }, { passive: true });

    document.body.appendChild(toast);

    requestAnimationFrame(() => {
        toast.classList.add('show');
    });

    toastTimeout = setTimeout(() => {
        dismissToast();
    }, isError ? 3600 : 2500);
}

function dismissToast() {
    if (toastTimeout) {
        clearTimeout(toastTimeout);
        toastTimeout = null;
    }
    const existing = document.getElementById('toastNotification');
    if (existing) {
        existing.classList.remove('show');
        setTimeout(() => {
            if (existing && existing.parentNode) existing.remove();
        }, 230);
    }
}

// Read active promotion & delivery settings from server payload or latest AJAX response
function getPromoSettings(offerInfo = null) {
    if (offerInfo && typeof offerInfo === 'object') {
        window.livePromoSettings = offerInfo;
    }
    if (window.livePromoSettings && typeof window.livePromoSettings === 'object') {
        return window.livePromoSettings;
    }
    const defaults = {
        is_active: true,
        campaign_name: 'Special Seasonal Offer',
        bundle_discount_enabled: false,
        bundle_min_jars: 2,
        bundle_discount_amount: 0,
        bundle_discount_label: 'Special Offer Discount',
        bundle_apply_mode: 'EXACT',
        inside_dhaka_delivery_fee: 80,
        inside_dhaka_extra_per_jar: 0,
        outside_dhaka_delivery_fee: 130,
        outside_dhaka_extra_per_jar: 0,
        extra_jar_start_from: 5,
        standard_delivery_fee: 130,
        short_delivery_badge: 'Dhaka ৳80 • Outside ৳130',
        is_uniform_flat_delivery: false,
        free_delivery_enabled: false,
        free_delivery_min_jars: 4,
        free_delivery_apply_mode: 'EXACT',
        free_delivery_qty_text: 'exact 4 jars',
        delivery_notice_text: 'Inside Dhaka ৳80 • Outside Dhaka ৳130.',
        advance_payment_discount_enabled: false,
        advance_payment_discount_percent: 0,
        advance_payment_discount_label: 'Advance Payment OFF'
    };
    const dataEl = document.getElementById('promoSettingsData');
    if (dataEl) {
        try {
            const parsed = JSON.parse(dataEl.textContent || '{}');
            window.livePromoSettings = Object.assign({}, defaults, parsed);
            return window.livePromoSettings;
        } catch (e) {
            console.warn('Could not parse promoSettingsData:', e);
        }
    }
    return defaults;
}

function formatDiscountLabel(promo, cartData = null) {
    const bundleLabel = (promo && promo.bundle_discount_label) ? promo.bundle_discount_label : 'Special Offer Discount';
    if (cartData) {
        const hasBundle = parseFloat(cartData.cart_bundle_discount || 0) > 0;
        const hasCoupon = parseFloat(cartData.cart_coupon_discount || 0) > 0;
        const couponCode = cartData.applied_coupon_code || '';
        if (hasBundle && hasCoupon) {
            return `🎁 ${bundleLabel} + Coupon (${couponCode})`;
        }
        if (hasCoupon && !hasBundle) {
            return `🎟️ Coupon (${couponCode || 'Applied'})`;
        }
    }
    return `🎁 ${bundleLabel}`;
}

function isPromoFreeDeliveryUnlocked(promo, totalItems) {
    const p = promo || getPromoSettings();
    const count = parseInt(totalItems, 10) || 0;
    if (count <= 0 || !Boolean(p.is_active) || !Boolean(p.free_delivery_enabled)) {
        return false;
    }
    const freeMin = Math.max(1, parseInt(p.free_delivery_min_jars, 10) || 4);
    const freeMode = p.free_delivery_apply_mode || 'EXACT';
    return freeMode === 'EXACT' ? count === freeMin : count >= freeMin;
}

function computeZoneDeliveryFee(promo, totalItems, zone = 'INSIDE_DHAKA') {
    const p = promo || getPromoSettings();
    const count = Math.max(1, parseInt(totalItems, 10) || 1);
    if (isPromoFreeDeliveryUnlocked(p, count)) {
        return 0;
    }
    const startJar = Math.max(2, parseInt(p.extra_jar_start_from, 10) || 5);
    const extraJars = Math.max(0, count - (startJar - 1));
    const normZone = String(zone || 'INSIDE_DHAKA').toUpperCase();
    if (normZone === 'INSIDE_DHAKA' || normZone === 'DHAKA' || normZone === 'DHAKA_CITY') {
        const base = parseFloat(p.inside_dhaka_delivery_fee !== undefined ? p.inside_dhaka_delivery_fee : (p.standard_delivery_fee !== undefined ? p.standard_delivery_fee : 80)) || 0;
        const ext = parseFloat(p.inside_dhaka_extra_per_jar || 0) || 0;
        return Math.max(0, base + ext * extraJars);
    }
    const base = parseFloat(p.outside_dhaka_delivery_fee !== undefined ? p.outside_dhaka_delivery_fee : (p.standard_delivery_fee !== undefined ? p.standard_delivery_fee : 130)) || 0;
    const ext = parseFloat(p.outside_dhaka_extra_per_jar || 0) || 0;
    return Math.max(0, base + ext * extraJars);
}

// Unified Offer Progress Updater (Drawer, Cart Page & Checkout Page — Offers Only, No Delivery Fee Display)
function updateFreeDeliveryProgress(totalItems, offerInfo = null) {
    const count = parseInt(totalItems, 10) || 0;
    const promo = getPromoSettings(offerInfo);

    const isActive = Boolean(promo.is_active);
    const freeEnabled = isActive && Boolean(promo.free_delivery_enabled);
    const freeMin = Math.max(1, parseInt(promo.free_delivery_min_jars, 10) || 4);
    const freeMode = promo.free_delivery_apply_mode || 'EXACT';
    const freeQtyLabel = freeMode === 'EXACT' ? `exact ${freeMin} jar${freeMin !== 1 ? 's' : ''}` : `${freeMin}+ jars`;
    const freeUnlocked = isPromoFreeDeliveryUnlocked(promo, count);

    const bundleEnabled = isActive && Boolean(promo.bundle_discount_enabled) && (parseFloat(promo.bundle_discount_amount) || 0) > 0;
    const bundleMin = Math.max(1, parseInt(promo.bundle_min_jars, 10) || 2);
    const bundleAmount = parseFloat(promo.bundle_discount_amount) || 0;
    const bundleAmountStr = bundleAmount % 1 === 0 ? String(parseInt(bundleAmount, 10)) : bundleAmount.toFixed(0);
    const bundleLabel = promo.bundle_discount_label || `${bundleMin}-Jar Flat ৳${bundleAmountStr} OFF`;
    const bundleMode = promo.bundle_apply_mode || 'EXACT';
    const bundleUnlocked = bundleEnabled && (bundleMode === 'EXACT' ? count === bundleMin : count >= bundleMin);

    const advancePct = parseFloat(promo.advance_payment_discount_percent || 0) || 0;
    const advanceEnabled = isActive && Boolean(promo.advance_payment_discount_enabled) && advancePct > 0;
    const advancePctStr = advancePct % 1 === 0 ? String(parseInt(advancePct, 10)) : advancePct.toFixed(0);

    const hasAnyOffer = freeEnabled || bundleEnabled || advanceEnabled;

    let state = {
        bannerBg: 'bg-amber-50/90 border-amber-200 text-amber-950',
        icon: '🎁',
        msgHtml: '',
        subtext: '',
        badgeClass: 'bg-amber-400 text-slate-950',
        badgeText: '',
        barClass: 'bg-amber-500',
        barWidth: '0%',
    };

    if (freeEnabled) {
        if (freeUnlocked) {
            state = {
                bannerBg: 'bg-emerald-50 border-emerald-200 text-emerald-950',
                icon: '🎉',
                msgHtml: '<strong>FREE Delivery Unlocked!</strong>',
                subtext: bundleUnlocked
                    ? `Plus ${bundleLabel} applied automatically!`
                    : 'Your order qualifies for ৳0 nationwide courier delivery!',
                badgeClass: 'bg-emerald-600 text-white',
                badgeText: 'FREE',
                barClass: 'bg-emerald-600',
                barWidth: '100%',
            };
        } else if (count < freeMin) {
            const needed = Math.max(1, freeMin - count);
            const pct = Math.min(100, Math.round((count / freeMin) * 100));
            state = {
                bannerBg: 'bg-amber-50/90 border-amber-200 text-amber-950',
                icon: '🚚',
                msgHtml: count > 0
                    ? `Add <strong>${needed} more jar${needed > 1 ? 's' : ''}</strong> for <strong>FREE Delivery</strong>!`
                    : `<strong>FREE Delivery</strong> on ${freeQtyLabel}!`,
                subtext: bundleUnlocked
                    ? `🎁 ${bundleLabel} applied! Add ${needed} more jar${needed > 1 ? 's' : ''} for FREE delivery.`
                    : `Order ${freeQtyLabel} to unlock FREE delivery!`,
                badgeClass: 'bg-amber-400 text-slate-950',
                badgeText: `${count}/${freeMin} Jars`,
                barClass: 'bg-amber-500',
                barWidth: `${pct}%`,
            };
        } else {
            // count > freeMin in EXACT mode
            state = {
                bannerBg: bundleUnlocked ? 'bg-emerald-50 border-emerald-200 text-emerald-950' : 'bg-amber-50/90 border-amber-200 text-amber-950',
                icon: bundleUnlocked ? '🎉' : '🚚',
                msgHtml: bundleUnlocked
                    ? `<strong>${bundleLabel} Unlocked!</strong>`
                    : `<strong>FREE Delivery</strong> applies on ${freeQtyLabel}`,
                subtext: `FREE delivery offer is valid on ${freeQtyLabel}.`,
                badgeClass: bundleUnlocked ? 'bg-emerald-600 text-white' : 'bg-amber-400 text-slate-950',
                badgeText: `Exact ${freeMin} Jars`,
                barClass: bundleUnlocked ? 'bg-emerald-600' : 'bg-amber-500',
                barWidth: bundleUnlocked ? '100%' : '0%',
            };
        }
    } else if (bundleEnabled) {
        if (bundleUnlocked) {
            state = {
                bannerBg: 'bg-emerald-50 border-emerald-200 text-emerald-950',
                icon: '🎉',
                msgHtml: `<strong>${bundleLabel} Unlocked!</strong>`,
                subtext: `You saved ৳${bundleAmountStr} automatically on this order!`,
                badgeClass: 'bg-emerald-600 text-white',
                badgeText: `-৳${bundleAmountStr}`,
                barClass: 'bg-emerald-600',
                barWidth: '100%',
            };
        } else if (count < bundleMin) {
            const needed = Math.max(1, bundleMin - count);
            const pct = Math.min(100, Math.round((count / bundleMin) * 100));
            state = {
                bannerBg: 'bg-amber-50/90 border-amber-200 text-amber-950',
                icon: '🎁',
                msgHtml: count > 0
                    ? `Add <strong>${needed} more jar${needed > 1 ? 's' : ''}</strong> to get <strong>${bundleLabel}</strong>!`
                    : `<strong>${bundleLabel}</strong> on ${bundleMin}${bundleMode === 'AT_LEAST' ? '+' : ''} jars!`,
                subtext: `Order ${bundleMin}${bundleMode === 'AT_LEAST' ? '+' : ''} jars for instant ৳${bundleAmountStr} discount!`,
                badgeClass: 'bg-amber-400 text-slate-950',
                badgeText: `${count}/${bundleMin} Jars`,
                barClass: 'bg-amber-500',
                barWidth: `${pct}%`,
            };
        } else {
            state = {
                bannerBg: 'bg-amber-50/90 border-amber-200 text-amber-950',
                icon: '🎁',
                msgHtml: `<strong>${bundleLabel}</strong>`,
                subtext: `Applies on exact ${bundleMin} jars.`,
                badgeClass: 'bg-amber-400 text-slate-950',
                badgeText: `Exact ${bundleMin} Jars`,
                barClass: 'bg-amber-500',
                barWidth: '0%',
            };
        }
    } else if (advanceEnabled) {
        state = {
            bannerBg: 'bg-pink-50/90 border-pink-200 text-pink-950',
            icon: '💳',
            msgHtml: `<strong>Extra ${advancePctStr}% OFF on bKash!</strong>`,
            subtext: `Pay via bKash at checkout for instant ${advancePctStr}% savings!`,
            badgeClass: 'bg-pink-600 text-white',
            badgeText: `${advancePctStr}% OFF`,
            barClass: 'bg-pink-500',
            barWidth: count > 0 ? '100%' : '0%',
        };
    }

    // 1. Drawer Elements
    const drawerBanner = document.getElementById('drawerFreeDeliveryBanner');
    const drawerIcon = document.getElementById('drawerFreeDeliveryIcon');
    const freeMsgEl = document.getElementById('drawerFreeDeliveryMsg');
    const drawerSubtext = document.getElementById('drawerFreeDeliverySubtext');
    const drawerBadge = document.getElementById('drawerFreeDeliveryBadge');
    const freeBarEl = document.getElementById('drawerFreeDeliveryBar');

    if (drawerBanner) {
        if (!hasAnyOffer) {
            drawerBanner.classList.add('hidden');
        } else {
            drawerBanner.className = `p-3 border-b text-xs transition-all ${state.bannerBg}`;
            if (drawerIcon) drawerIcon.innerText = state.icon;
            if (freeMsgEl) freeMsgEl.innerHTML = state.msgHtml;
            if (drawerSubtext) drawerSubtext.innerText = state.subtext;
            if (drawerBadge) {
                drawerBadge.className = `text-[9.5px] uppercase font-black tracking-wider px-2 py-0.5 rounded-full shrink-0 whitespace-nowrap mt-0.5 ${state.badgeClass}`;
                drawerBadge.innerText = state.badgeText;
            }
            if (freeBarEl) {
                freeBarEl.className = `h-1 rounded-full transition-all duration-500 ${state.barClass}`;
                freeBarEl.style.width = state.barWidth;
            }
        }
    }

    // 2. Cart & Checkout Page Banner Elements
    const pageFreeBanner = document.getElementById('freeDeliveryBanner');
    const pageFreeIcon = document.getElementById('freeDeliveryIcon');
    const pageFreeText = document.getElementById('freeDeliveryText');
    const pageFreeProgress = document.getElementById('freeDeliveryProgressBar');
    const pageFreeSubtext = document.getElementById('freeDeliverySubtext');
    const pageFreeBadge = document.getElementById('freeDeliveryBadge');

    if (pageFreeBanner) {
        if (!hasAnyOffer) {
            pageFreeBanner.classList.add('hidden');
        } else {
            pageFreeBanner.className = `px-2.5 py-2 rounded-xl border text-[11px] font-bold transition-all ${state.bannerBg}`;
            if (pageFreeIcon) pageFreeIcon.innerText = state.icon;
            if (pageFreeText) pageFreeText.innerHTML = state.msgHtml;
            if (pageFreeProgress) {
                pageFreeProgress.className = `h-1 rounded-full transition-all duration-500 ${state.barClass}`;
                pageFreeProgress.style.width = state.barWidth;
            }
            if (pageFreeSubtext) pageFreeSubtext.innerText = state.subtext;
            if (pageFreeBadge) {
                pageFreeBadge.className = `text-[9.5px] uppercase font-black tracking-wider px-2 py-0.5 rounded-full shrink-0 whitespace-nowrap ${state.badgeClass}`;
                pageFreeBadge.innerText = state.badgeText;
            }
        }
    }
}

// Render dynamic cart items inside Drawer
function renderCartDrawer(items, subtotal, discount, cartData = null) {
    const drawerItems = document.getElementById('cartDrawerItems');
    if (!drawerItems) return;

    const promo = getPromoSettings(cartData ? cartData.offer_info : null);
    const totalItems = items ? items.reduce((sum, itm) => sum + (itm.quantity || 0), 0) : 0;
    updateFreeDeliveryProgress(totalItems, cartData ? cartData.offer_info : null);

    const subVal = parseFloat(subtotal || 0) || 0;
    const discVal = parseFloat(discount || 0) || 0;

    const drawerSubtotal = document.getElementById('drawerSubtotal');
    if (drawerSubtotal && subtotal !== undefined) {
        drawerSubtotal.innerText = subVal.toFixed(2);
    }

    const drawerItemCount = document.getElementById('drawerItemCount');
    if (drawerItemCount) {
        drawerItemCount.innerText = totalItems;
    }

    const drawerDiscountRow = document.getElementById('drawerDiscountRow');
    const drawerDiscountLabel = document.getElementById('drawerDiscountLabel');
    const drawerDiscountEl = document.getElementById('drawerDiscount');
    if (drawerDiscountRow) {
        if (discVal > 0) {
            drawerDiscountRow.classList.remove('hidden');
            if (drawerDiscountLabel) {
                drawerDiscountLabel.innerText = formatDiscountLabel(promo, cartData);
            }
            if (drawerDiscountEl) {
                drawerDiscountEl.innerText = discVal.toFixed(2);
            }
        } else {
            drawerDiscountRow.classList.add('hidden');
            if (drawerDiscountEl) drawerDiscountEl.innerText = '0.00';
        }
    }

    // Update Drawer Free Delivery Offer Badge & Net Cart Total (No Delivery Fee in Cart)
    const fallbackFree = isPromoFreeDeliveryUnlocked(promo, totalItems);
    const isFreeDelivery = cartData && cartData.free_delivery_unlocked !== undefined
        ? Boolean(cartData.free_delivery_unlocked)
        : fallbackFree;
    const netTotalVal = Math.max(0, subVal - discVal);

    const drawerFreeRow = document.getElementById('drawerFreeDeliveryRow');
    if (drawerFreeRow) {
        drawerFreeRow.classList.toggle('hidden', !isFreeDelivery);
    }
    const drawerShipHint = document.getElementById('drawerShippingHint');
    if (drawerShipHint) {
        drawerShipHint.classList.toggle('hidden', isFreeDelivery);
    }

    const drawerEstimatedTotal = document.getElementById('drawerEstimatedTotal');
    if (drawerEstimatedTotal) {
        drawerEstimatedTotal.innerText = netTotalVal.toFixed(2);
    }

    const drawerFooter = document.getElementById('cartDrawerFooter');

    if (!items || items.length === 0) {
        if (drawerFooter) drawerFooter.classList.add('hidden');
        drawerItems.innerHTML = `
            <div class="text-center py-12 px-4" id="emptyCartMessage">
                <div class="w-20 h-20 bg-brand-50 rounded-full flex items-center justify-center mx-auto mb-4 text-3xl">
                    🥒
                </div>
                <h4 class="font-display font-extrabold text-gray-900 text-lg">Your cart is empty.</h4>
                <p class="text-xs sm:text-sm font-semibold text-brand-600 mt-1 mb-6">Pick some crunch first! 🌿</p>
                <a href="/#pickle-menu" onclick="toggleCartDrawer(false)" class="inline-block bg-brand-600 hover:bg-brand-700 text-white text-xs font-bold px-5 py-2.5 rounded-xl shadow-sm transition">
                    Explore Flavors
                </a>
            </div>
        `;
    } else {
        if (drawerFooter) drawerFooter.classList.remove('hidden');
        drawerItems.innerHTML = items.map(item => {
            const itemKey = item.item_key || item.product_id;
            return `
            <div class="flex gap-2.5 p-2.5 rounded-xl bg-gray-50/80 border border-gray-100 relative group" id="drawer-item-${itemKey}">
                <img src="${item.image_url}" alt="${item.name}" class="w-12 h-12 sm:w-14 sm:h-14 object-cover rounded-lg border border-gray-200 bg-white flex-shrink-0">
                <div class="flex-1 min-w-0">
                    <div class="flex items-start justify-between gap-1">
                        <h4 class="font-bold text-xs sm:text-sm text-gray-900 truncate">${item.name}</h4>
                        <button onclick="ajaxUpdateCart('${itemKey}', 'remove')" class="text-gray-400 hover:text-rose-500 text-xs p-0.5" title="Remove">
                            <i class="fa-solid fa-trash-can"></i>
                        </button>
                    </div>
                    <p class="text-[11px] text-gray-500">
                        ${item.weight}g Jar • ৳${parseFloat(item.price).toFixed(2)}
                    </p>
                    <div class="flex items-center justify-between mt-1.5">
                        <div class="flex items-center border border-gray-200 rounded-lg bg-white overflow-hidden shadow-xs">
                            <button onclick="ajaxUpdateCart('${itemKey}', 'decrease')" class="px-2 py-0.5 text-xs text-gray-600 hover:bg-gray-100 active:bg-gray-200 font-bold">-</button>
                            <span class="px-2.5 py-0.5 text-xs font-bold text-gray-900 border-x border-gray-100" id="drawer-qty-${itemKey}">${item.quantity}</span>
                            <button onclick="ajaxUpdateCart('${itemKey}', 'increase')" class="px-2 py-0.5 text-xs text-gray-600 hover:bg-gray-100 active:bg-gray-200 font-bold">+</button>
                        </div>
                        <span class="font-display font-bold text-xs sm:text-sm text-emerald-700" id="drawer-total-${itemKey}">৳${parseFloat(item.total_price).toFixed(2)}</span>
                    </div>
                </div>
            </div>
            `;
        }).join('');
    }
    requestAnimationFrame(updateCartDrawerScrollHint);
}

// AJAX Add To Cart (Adds item smoothly, updates badges & progress bar, opens cart drawer with Proceed to Checkout)
async function ajaxAddToCart(productId, quantity = 1, btnEl = null, variant = '') {
    if (!btnEl && typeof event !== 'undefined' && event && event.currentTarget) {
        btnEl = event.currentTarget;
    }
    if (btnEl && btnEl.dataset && btnEl.dataset.addingBusy === '1') {
        return false;
    }

    let originalBtnHTML = '';
    if (btnEl) {
        if (btnEl.dataset) btnEl.dataset.addingBusy = '1';
        originalBtnHTML = btnEl.innerHTML;
        btnEl.disabled = true;
        btnEl.innerHTML = '<i class="fa-solid fa-spinner fa-spin text-xs"></i> <span>Adding...</span>';
    }

    const formData = new FormData();
    formData.append('quantity', quantity);
    
    // Check if variant was passed explicitly or inside product detail form
    if (variant) {
        formData.append('variant', variant);
    } else if (!btnEl || (btnEl.closest && btnEl.closest('form[action*="/cart/add/"]'))) {
        const variantInput = document.querySelector('form[action*="/cart/add/"] input[name="variant"]:checked, form[action*="/cart/add/"] input[name="variant"][type="hidden"]');
        if (variantInput && variantInput.value) {
            formData.append('variant', variantInput.value);
        }
    }
    const token = getCsrfToken();
    if (token) {
        formData.append('csrfmiddlewaretoken', token);
    }

    try {
        const response = await fetch(`/cart/add/${productId}/?format=json`, {
            method: 'POST',
            headers: {
                'X-CSRFToken': token,
                'X-Requested-With': 'XMLHttpRequest'
            },
            body: formData
        });

        if (!response.ok) {
            let errorMsg = 'Failed to add item to bag';
            try {
                const errData = await response.json();
                if (errData && errData.error) errorMsg = errData.error;
            } catch(e) {}
            showInlineStockError(errorMsg);
            if (btnEl) {
                if (btnEl.dataset) delete btnEl.dataset.addingBusy;
                btnEl.innerHTML = originalBtnHTML;
                btnEl.disabled = false;
            }
            return false;
        }

        const data = await response.json();
        if (data.success) {
            clearInlineStockError();
            if (typeof fbq === 'function' && data.added_product) {
                const addPrice = parseFloat(data.added_product.price) || 0;
                const addQty = parseInt(data.added_product.quantity, 10) || 1;
                const totalVal = Math.round(addPrice * addQty * 100) / 100;
                const CATALOG_MAP = {
                    9: 'JAR-1', 10: 'JAR-2', 11: 'JAR-3', 12: 'JAR-4',
                    14: 'JAR-5', 15: 'JAR-6', 16: 'JAR-7', 17: 'JAR-8',
                    18: 'JAR-9', 19: 'JAR-10', 20: 'JAR-11', 21: 'JAR-12',
                    22: 'JAR-13', 23: 'JAR-14', 24: 'JAR-15', 25: 'JAR-16'
                };
                const pId = parseInt(data.added_product.id, 10);
                const catalogContentId = String(data.added_product.content_id || CATALOG_MAP[pId] || ('JAR-' + pId));
                const atcPayload = {
                    content_name: String(data.added_product.name || ''),
                    content_ids: [catalogContentId],
                    content_type: 'product',
                    value: totalVal,
                    currency: 'BDT'
                };
                if (data.meta_event_id) {
                    fbq('track', 'AddToCart', atcPayload, { eventID: String(data.meta_event_id) });
                } else {
                    fbq('track', 'AddToCart', atcPayload);
                }
            }

            updateCartBadges(data.cart_total_items, data.cart_subtotal, data.offer_info);
            if (data.items) {
                renderCartDrawer(data.items, data.cart_subtotal, data.cart_discount, data);
            }

            // Display compact top toast confirmation instead of auto-popping the cart drawer
            const addedName = (data.added_product && data.added_product.name) ? data.added_product.name : 'Jar';
            showToast(`${addedName} added!`);
            
            if (btnEl) {
                btnEl.innerHTML = '<i class="fa-solid fa-check text-xs"></i> <span>Added!</span>';
                setTimeout(() => {
                    if (btnEl.dataset) delete btnEl.dataset.addingBusy;
                    btnEl.innerHTML = originalBtnHTML;
                    btnEl.disabled = false;
                }, 1400);
            }
            return true;
        } else {
            showInlineStockError(data.error || 'Failed to add item to bag');
            if (btnEl) {
                if (btnEl.dataset) delete btnEl.dataset.addingBusy;
                btnEl.innerHTML = originalBtnHTML;
                btnEl.disabled = false;
            }
            return false;
        }
    } catch (err) {
        console.error('Error adding to cart:', err);
        showInlineStockError(err.message || 'Error adding item to bag');
        if (btnEl) {
            if (btnEl.dataset) delete btnEl.dataset.addingBusy;
            btnEl.innerHTML = originalBtnHTML;
            btnEl.disabled = false;
        }
        return false;
    }
}

// Alias for quickAddToCart (used in related products)
function quickAddToCart(productId, quantity = 1, btnEl = null, variant = '') {
    return ajaxAddToCart(productId, quantity, btnEl, variant);
}

// AJAX Update Cart item quantity (+ / - / remove)
async function ajaxUpdateCart(itemKey, action) {
    const token = getCsrfToken();
    const activeCartZone = window.cartSelectedZone || 'INSIDE_DHAKA';
    try {
        const response = await fetch('/cart/update-ajax/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': token,
                'X-Requested-With': 'XMLHttpRequest'
            },
            body: JSON.stringify({
                product_id: itemKey,
                item_key: itemKey,
                action: action,
                zone: activeCartZone
            })
        });

        if (!response.ok) {
            throw new Error(`Server returned HTTP ${response.status}`);
        }

        const data = await response.json();
        if (data.success) {
            clearInlineStockError();
            const promo = getPromoSettings(data.offer_info);
            updateCartBadges(data.cart_total_items, data.cart_subtotal, data.offer_info);

            // If we have the full items list, re-render drawer (also updates #drawerDiscountRow, delivery & total)
            if (data.items) {
                renderCartDrawer(data.items, data.cart_subtotal, data.cart_discount, data);
            }

            // Update item quantity in cart page (if on /cart/)
            const targetKey = data.item_key || itemKey;
            const pageQty = document.getElementById(`cart-page-qty-${targetKey}`) || document.getElementById(`cart-page-qty-${itemKey}`);
            const pageTotal = document.getElementById(`cart-page-total-${targetKey}`) || document.getElementById(`cart-page-total-${itemKey}`);
            const pageItem = document.getElementById(`cart-page-item-${targetKey}`) || document.getElementById(`cart-page-item-${itemKey}`);

            if (data.item_quantity > 0) {
                if (pageQty) pageQty.innerText = data.item_quantity;
                if (pageTotal) pageTotal.innerText = `৳${parseFloat(data.item_total).toFixed(2)}`;
            } else {
                if (pageItem) pageItem.remove();
                if (data.cart_total_items === 0 && window.location.pathname.includes('/cart/')) {
                    location.reload();
                }
            }

            // Update subtotal, offer discount & delivery texts on cart page
            const subVal = parseFloat(data.cart_subtotal || 0) || 0;
            const discountVal = parseFloat(data.cart_discount || 0) || 0;
            const pageSub = document.getElementById('pageCartSubtotal');
            if (pageSub) pageSub.innerText = subVal.toFixed(2);

            const pageDiscountRow = document.getElementById('pageCartDiscountRow');
            const pageDiscountLabel = document.getElementById('pageCartDiscountLabel');
            const pageDiscountEl = document.getElementById('pageCartDiscount');
            if (pageDiscountRow) {
                if (discountVal > 0) {
                    pageDiscountRow.classList.remove('hidden');
                    if (pageDiscountLabel) pageDiscountLabel.innerText = formatDiscountLabel(promo, data);
                    if (pageDiscountEl) pageDiscountEl.innerText = discountVal.toFixed(2);
                } else {
                    pageDiscountRow.classList.add('hidden');
                    if (pageDiscountEl) pageDiscountEl.innerText = '0.00';
                }
            }

            const isFreeDelivery = Boolean(data.free_delivery_unlocked);
            const pageFreeRow = document.getElementById('pageCartFreeDeliveryRow');
            if (pageFreeRow) {
                pageFreeRow.classList.toggle('hidden', !isFreeDelivery);
            }
            const pageShipHint = document.getElementById('pageCartShippingHint');
            if (pageShipHint) {
                pageShipHint.innerText = isFreeDelivery ? '🎉 Free delivery unlocked!' : 'Delivery calculated at checkout';
            }

            const pageTot = document.getElementById('pageCartTotal');
            if (pageTot) {
                const netTot = Math.max(0, subVal - discountVal);
                pageTot.innerText = netTot.toFixed(2);
            }

            const pageWeight = document.getElementById('pageCartWeightKg');
            if (pageWeight && data.total_weight_kg !== undefined) {
                pageWeight.innerText = data.total_weight_kg;
            }

            const pageItemBadge = document.getElementById('pageCartItemCountBadge');
            if ( pageItemBadge && data.cart_total_items !== undefined) {
                const count = parseInt(data.cart_total_items, 10) || 0;
                pageItemBadge.innerText = `${count} Jar${count > 1 ? 's' : ''}`;
            }
        } else if (data && data.error) {
            showInlineStockError(data.error);
        }
    } catch (err) {
        console.error('Error updating cart:', err);
    }
}

// Update header and mobile bottom bar badges
function updateCartBadges(count, subtotal, offerInfo = null) {
    const badge = document.getElementById('cartBadgeCount');
    const mobileBadge = document.getElementById('mobileCartBadge');
    const mobileSubtotal = document.getElementById('mobileCartSubtotal');
    const drawerItemCount = document.getElementById('drawerItemCount');
    const drawerSubtotal = document.getElementById('drawerSubtotal');

    if (badge) {
        badge.innerText = count;
        badge.classList.remove('opacity-75');
        badge.classList.add('scale-125');
        setTimeout(() => badge.classList.remove('scale-125'), 300);
    }
    if (mobileBadge) {
        mobileBadge.innerText = count;
        mobileBadge.classList.add('scale-125');
        setTimeout(() => mobileBadge.classList.remove('scale-125'), 300);
    }
    if (mobileSubtotal && subtotal !== undefined) mobileSubtotal.innerText = parseFloat(subtotal).toFixed(2);
    if (drawerItemCount) drawerItemCount.innerText = count;
    if (drawerSubtotal && subtotal !== undefined) drawerSubtotal.innerText = parseFloat(subtotal).toFixed(2);

    const drawerFooter = document.getElementById('cartDrawerFooter');
    if (drawerFooter) {
        if ((parseInt(count, 10) || 0) > 0) {
            drawerFooter.classList.remove('hidden');
        } else {
            drawerFooter.classList.add('hidden');
        }
    }

    updateFreeDeliveryProgress(count || 0, offerInfo);
}

// Attach event listener for product detail page add to cart form if present
document.addEventListener('DOMContentLoaded', () => {
    const initialBadge = document.getElementById('cartBadgeCount');
    if (initialBadge) {
        updateFreeDeliveryProgress(parseInt(initialBadge.innerText.trim(), 10) || 0);
    }
    const productDetailForm = document.querySelector('form[action*="/cart/add/"]');
    if (productDetailForm) {
        productDetailForm.addEventListener('submit', async (e) => {
            const submitter = e.submitter || document.activeElement;
            const isBuyNow = submitter && submitter.getAttribute('name') === 'buy_now' && submitter.getAttribute('value') === '1';

            // If user clicked "Order Now", let the form submit or add via AJAX and immediately redirect to checkout
            if (isBuyNow) {
                e.preventDefault();
                const action = productDetailForm.getAttribute('action');
                const match = action.match(/\/cart\/add\/(\d+)\//);
                const qtyInput = document.getElementById('productQtyInput');
                const quantity = qtyInput ? parseInt(qtyInput.value, 10) || 1 : 1;

                if (match && match[1]) {
                    const originalHTML = submitter.innerHTML;
                    submitter.dataset.origHtml = originalHTML;
                    submitter.disabled = true;
                    submitter.innerHTML = '<i class="fa-solid fa-spinner fa-spin text-xs"></i> <span>Redirecting...</span>';
                    const addedOk = await ajaxAddToCart(match[1], quantity, null);
                    if (addedOk) {
                        window.location.href = '/checkout/';
                    } else {
                        submitter.disabled = false;
                        submitter.innerHTML = originalHTML;
                    }
                } else {
                    productDetailForm.submit();
                }
                return;
            }

            e.preventDefault();
            const action = productDetailForm.getAttribute('action');
            const match = action.match(/\/cart\/add\/(\d+)\//);
            const qtyInput = document.getElementById('productQtyInput');
            const quantity = qtyInput ? parseInt(qtyInput.value, 10) || 1 : 1;
            const addBtn = submitter && submitter.tagName === 'BUTTON' ? submitter : null;
            
            if (match && match[1]) {
                ajaxAddToCart(match[1], quantity, addBtn);
            } else {
                productDetailForm.submit();
            }
        });
    }
});

// Reset any spinning Order Now / Order Pack buttons when returning via browser Back button (bfcache)
window.addEventListener('pageshow', function () {
    document.querySelectorAll('button[data-orig-html]').forEach(function (btn) {
        if (btn.dataset.origHtml) {
            btn.disabled = false;
            btn.innerHTML = btn.dataset.origHtml;
            delete btn.dataset.origHtml;
        }
    });
});

// Global Coupon Code Management (Checkout View)
async function applyCouponCode(inputId) {
    const inputEl = document.getElementById(inputId) || document.getElementById('checkoutCouponInput');
    const code = inputEl ? inputEl.value.trim().toUpperCase() : '';
    
    const msgEl = document.getElementById('checkoutCouponMsg');
    const showMsg = (text, isError = false) => {
        if (!msgEl) return;
        msgEl.innerHTML = text;
        msgEl.className = isError 
            ? 'text-[11px] font-bold mt-1.5 text-rose-600 block' 
            : 'text-[11px] font-bold mt-1.5 text-emerald-700 block';
    };

    if (!code) {
        showMsg('<i class="fa-solid fa-circle-exclamation"></i> Please enter a coupon code.', true);
        if (inputEl) inputEl.focus();
        return;
    }

    const token = getCsrfToken();
    let currentZone = 'INSIDE_DHAKA';
    const zoneChecked = document.querySelector('input[name="delivery_zone"]:checked');
    const hiddenZoneEl = document.getElementById('delivery_zone');
    if (zoneChecked && zoneChecked.value) {
        currentZone = zoneChecked.value;
    } else if (hiddenZoneEl && hiddenZoneEl.value) {
        currentZone = hiddenZoneEl.value;
    }
    const phoneInput = document.querySelector('input[name="customer_phone"]');
    const customerPhone = phoneInput ? phoneInput.value.trim() : '';

    try {
        const response = await fetch('/cart/apply-coupon/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': token,
                'X-Requested-With': 'XMLHttpRequest'
            },
            body: JSON.stringify({
                coupon_code: code,
                zone: currentZone,
                customer_phone: customerPhone
            })
        });

        let data;
        try {
            data = await response.json();
        } catch (jsonErr) {
            showMsg('<i class="fa-solid fa-triangle-exclamation"></i> Could not parse response from server.', true);
            return;
        }

        if (data.success) {
            showMsg(data.message || 'Coupon applied successfully!', false);
            
            // Sync Coupon Badge & Input
            const group = document.getElementById('checkoutCouponInputGroup');
            const badge = document.getElementById('checkoutCouponAppliedBadge');
            const toggleBtn = document.getElementById('checkoutCouponToggleBtn');
            const couponBox = document.getElementById('checkoutCouponBox');
            const codeText = document.getElementById('checkoutCouponCodeText');
            const discCode = document.getElementById('checkoutCouponDiscountCode');
            const input = document.getElementById('checkoutCouponInput');

            if (toggleBtn) toggleBtn.classList.add('hidden');
            if (couponBox) couponBox.classList.remove('hidden');
            if (group) group.classList.add('hidden');
            if (badge) badge.classList.remove('hidden');
            if (codeText) codeText.innerText = data.coupon_code || code;
            if (discCode) discCode.innerText = data.coupon_code || code;
            if (input) input.value = '';

            // Update Global Variables
            const bundleDiscVal = parseFloat(data.bundle_discount || 0);
            const couponDiscVal = parseFloat(data.coupon_discount || 0);
            const subtotalVal = parseFloat(data.cart_subtotal || 0);
            const deliveryFee = parseFloat(data.delivery_fee || 0);
            const isFree = data.free_delivery_unlocked || deliveryFee === 0;

            window.configuredBundleDiscount = bundleDiscVal;
            window.configuredCouponDiscount = couponDiscVal;
            window.subtotalValue = subtotalVal;
            window.isFreeDelivery = isFree;
            window.configuredDeliveryFee = isFree ? 0.0 : deliveryFee;

            // Direct DOM Updates: Subtotal
            const subEl = document.getElementById('checkoutSubtotal');
            if (subEl) subEl.innerText = subtotalVal.toFixed(2);

            // 1. Special Offer / Bundle Discount Row
            const bundleRow = document.getElementById('checkoutBundleDiscountRow');
            const bundleAmountEl = document.getElementById('checkoutBundleDiscount');
            if (bundleRow) {
                if (bundleDiscVal > 0) {
                    bundleRow.classList.remove('hidden');
                    if (bundleAmountEl) bundleAmountEl.innerText = bundleDiscVal.toFixed(2);
                } else {
                    bundleRow.classList.add('hidden');
                }
            }

            // 2. Separate Coupon Discount Row
            const couponRow = document.getElementById('checkoutCouponDiscountRow');
            const couponAmountEl = document.getElementById('checkoutCouponDiscount');
            if (couponRow) {
                if (couponDiscVal > 0) {
                    couponRow.classList.remove('hidden');
                    if (couponAmountEl) couponAmountEl.innerText = couponDiscVal.toFixed(2);
                } else {
                    couponRow.classList.add('hidden');
                }
            }

            // Delivery Fee
            const feeEl = document.getElementById('checkoutDeliveryFee');
            const noteEl = document.getElementById('checkoutDeliveryNote');
            if (feeEl) {
                if (isFree) {
                    feeEl.className = "font-black text-emerald-700 text-sm";
                    feeEl.innerText = "FREE";
                    if (noteEl) noteEl.innerHTML = '<strong class="text-emerald-700">🎉 Congratulations! You unlocked FREE delivery.</strong>';
                } else {
                    feeEl.className = "font-black text-slate-900 text-sm";
                    feeEl.innerText = `৳${deliveryFee.toFixed(2)}`;
                }
            }

            // Total Payable
            const grandTotal = parseFloat(data.grand_total || 0);
            const totalEls = [
                document.getElementById('checkoutTotal'),
                document.getElementById('bkashDueAmount'),
                document.getElementById('mobileSummaryTotal')
            ];
            totalEls.forEach(el => {
                if (el) el.innerText = grandTotal.toFixed(2);
            });

            if (typeof updateDeliveryFee === 'function') {
                try { updateDeliveryFee(); } catch (e) { console.error(e); }
            }

        } else {
            showMsg(`<i class="fa-solid fa-circle-xmark"></i> ${data.message || 'Invalid coupon code.'}`, true);
        }
    } catch (err) {
        console.error('Error applying coupon:', err);
        showMsg('<i class="fa-solid fa-triangle-exclamation"></i> Network error applying coupon. Please try again.', true);
    }
}

async function removeCouponCode() {
    const token = getCsrfToken();
    let currentZone = 'INSIDE_DHAKA';
    const zoneChecked = document.querySelector('input[name="delivery_zone"]:checked');
    const hiddenZoneEl = document.getElementById('delivery_zone');
    if (zoneChecked && zoneChecked.value) {
        currentZone = zoneChecked.value;
    } else if (hiddenZoneEl && hiddenZoneEl.value) {
        currentZone = hiddenZoneEl.value;
    }

    try {
        const response = await fetch('/cart/remove-coupon/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': token,
                'X-Requested-With': 'XMLHttpRequest'
            },
            body: JSON.stringify({
                zone: currentZone
            })
        });

        const data = await response.json();
        if (data.success) {
            const msgEl = document.getElementById('checkoutCouponMsg');
            if (msgEl) {
                msgEl.innerText = '';
                msgEl.classList.add('hidden');
            }

            const group = document.getElementById('checkoutCouponInputGroup');
            const badge = document.getElementById('checkoutCouponAppliedBadge');
            const toggleBtn = document.getElementById('checkoutCouponToggleBtn');
            const couponBox = document.getElementById('checkoutCouponBox');
            const codeText = document.getElementById('checkoutCouponCodeText');
            const discCode = document.getElementById('checkoutCouponDiscountCode');
            const input = document.getElementById('checkoutCouponInput');

            if (toggleBtn) toggleBtn.classList.remove('hidden');
            if (couponBox) couponBox.classList.add('hidden');
            if (group) group.classList.remove('hidden');
            if (badge) badge.classList.add('hidden');
            if (codeText) codeText.innerText = '';
            if (discCode) discCode.innerText = '';
            if (input) input.value = '';

            // Update Global Variables
            const bundleDiscVal = parseFloat(data.bundle_discount || 0);
            const couponDiscVal = 0.0;
            const subtotalVal = parseFloat(data.cart_subtotal || 0);
            const deliveryFee = parseFloat(data.delivery_fee || 0);
            const isFree = data.free_delivery_unlocked || deliveryFee === 0;

            window.configuredBundleDiscount = bundleDiscVal;
            window.configuredCouponDiscount = couponDiscVal;
            window.subtotalValue = subtotalVal;
            window.isFreeDelivery = isFree;
            window.configuredDeliveryFee = isFree ? 0.0 : deliveryFee;

            // Direct DOM Updates: Subtotal
            const subEl = document.getElementById('checkoutSubtotal');
            if (subEl) subEl.innerText = subtotalVal.toFixed(2);

            // Hide Coupon Discount Row
            const couponRow = document.getElementById('checkoutCouponDiscountRow');
            if (couponRow) couponRow.classList.add('hidden');

            // Bundle Discount Row
            const bundleRow = document.getElementById('checkoutBundleDiscountRow');
            const bundleAmountEl = document.getElementById('checkoutBundleDiscount');
            if (bundleRow) {
                if (bundleDiscVal > 0) {
                    bundleRow.classList.remove('hidden');
                    if (bundleAmountEl) bundleAmountEl.innerText = bundleDiscVal.toFixed(2);
                } else {
                    bundleRow.classList.add('hidden');
                }
            }

            // Delivery Fee
            const feeEl = document.getElementById('checkoutDeliveryFee');
            const noteEl = document.getElementById('checkoutDeliveryNote');
            if (feeEl) {
                if (isFree) {
                    feeEl.className = "font-black text-emerald-700 text-sm";
                    feeEl.innerText = "FREE";
                    if (noteEl) noteEl.innerHTML = '<strong class="text-emerald-700">🎉 Congratulations! You unlocked FREE delivery.</strong>';
                } else {
                    feeEl.className = "font-black text-slate-900 text-sm";
                    feeEl.innerText = `৳${deliveryFee.toFixed(2)}`;
                }
            }

            // Total Payable
            const grandTotal = parseFloat(data.grand_total || 0);
            const totalEls = [
                document.getElementById('checkoutTotal'),
                document.getElementById('bkashDueAmount'),
                document.getElementById('mobileSummaryTotal')
            ];
            totalEls.forEach(el => {
                if (el) el.innerText = grandTotal.toFixed(2);
            });

            if (typeof updateDeliveryFee === 'function') {
                try { updateDeliveryFee(); } catch (e) { console.error(e); }
            }
        }
    } catch (err) {
        console.error('Error removing coupon:', err);
    }
}
