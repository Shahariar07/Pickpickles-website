import os
import re
import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True, blank=True)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=50, default="fa-jar", help_text="FontAwesome icon class name")

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ['name']

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


CATALOG_ID_MAP = {
    9: 'JAR-1',
    10: 'JAR-2',
    11: 'JAR-3',
    12: 'JAR-4',
    14: 'JAR-5',
    15: 'JAR-6',
    16: 'JAR-7',
    17: 'JAR-8',
    18: 'JAR-9',
    19: 'JAR-10',
    20: 'JAR-11',
    21: 'JAR-12',
    22: 'JAR-13',
    23: 'JAR-14',
    24: 'JAR-15',
    25: 'JAR-16',
}


class Product(models.Model):
    SPICE_CHOICES = [
        ('MILD', 'Mild & Refreshing 🌿'),
        ('MEDIUM', 'Medium Zest 🌶️'),
        ('HOT', 'Hot & Tangy 🔥'),
        ('NAGA', 'Fire Naga Hot 💣'),
    ]

    CUT_CHOICES = [
        ('CHUNKS', 'Juicy Chunks / Cubes'),
        ('RINGS', 'Crisp Onion Rings'),
        ('SLICES', 'Crisp Slices'),
        ('CHIPS', 'Crinkle Cut Chips'),
        ('SPEARS', 'Spears / Long Slices'),
        ('WHOLE', 'Whole Pickles'),
        ('MEDLEY', 'Mixed Veggie Medley'),
        ('RELISH', 'Sweet & Savory Relish'),
    ]

    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name='products')
    tagline = models.CharField(max_length=255, help_text="Catchy tagline, e.g., 'Classic Artisanal Deli Crunch with Garlic & Whole Spices'")
    description = models.TextField()
    flavor_profile = models.CharField(max_length=255, default="Garlic, Bay Leaf, Peppercorn, Mustard Seed")
    pairing_suggestions = models.CharField(max_length=255, default="Smash Burgers, Fried Chicken, Shawarma, Beef Tehari, Biryani, Bhuna Khichuri, Steamed Rice")
    cut_style = models.CharField(max_length=20, choices=CUT_CHOICES, default='CHIPS')
    spice_level = models.CharField(max_length=20, choices=SPICE_CHOICES, default='MILD')
    crunch_rating = models.PositiveSmallIntegerField(default=5, help_text="Rating out of 5")
    jar_weight_grams = models.PositiveIntegerField(default=600, help_text="Net Weight in grams (e.g. 600g)")
    gross_weight_grams = models.PositiveIntegerField(default=850, help_text="Gross weight for delivery in grams (e.g. 850g)")
    
    price_bdt = models.DecimalField(max_digits=10, decimal_places=2, help_text="Price in BDT (৳)")
    original_price_bdt = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="Strike-through price if on sale")
    
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    image_url = models.CharField(max_length=500, blank=True, help_text="Optional fallback image URL or static asset path")
    
    is_featured = models.BooleanField(default=False, db_index=True)
    is_in_stock = models.BooleanField(default=True, db_index=True)
    allow_preorder = models.BooleanField(default=True, db_index=True, help_text="When stock is 0: True = Pre-Order (orderable), False = Stock Out (order blocked)")
    show_stock_count = models.BooleanField(default=False, help_text="Show remaining jar count publicly on the homepage & product page.")
    custom_badge = models.CharField(max_length=80, blank=True, default='', help_text="Promotional or urgency badge (e.g. '🥭 Final Season Batch!', '🔥 Limited Stock!')")
    stock_count = models.PositiveIntegerField(default=50, db_index=True)
    min_stock_threshold = models.PositiveIntegerField(default=15, help_text="Alert if stock falls below this number")
    target_stock_level = models.PositiveIntegerField(default=50, help_text="Ideal target inventory quantity")
    
    ingredients = models.TextField(default="Fresh Cucumbers, Filtered Water, Pure Cane Vinegar, Himalayan Pink Salt, Fresh Garlic, Bay Leaf (Tejpata), Mustard Seeds, Coriander, Black Peppercorn.")
    shelf_life = models.CharField(max_length=150, default="Always keep refrigerated for maximum crunch. Best enjoyed within 2 months.")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_featured', 'name']
        indexes = [
            models.Index(fields=['stock_count', 'name']),
            models.Index(fields=['-is_featured', 'name']),
            models.Index(fields=['is_in_stock']),
        ]


    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)

        is_new = self.pk is None
        old_price = None
        old_orig_price = None
        if not is_new:
            try:
                orig = Product.objects.filter(pk=self.pk).values('price_bdt', 'original_price_bdt').first()
                if orig:
                    old_price = orig['price_bdt']
                    old_orig_price = orig['original_price_bdt']
            except Exception:
                pass

        super().save(*args, **kwargs)

        if self.image and self.image.name:
            try:
                self._ensure_webp_sibling(self.image.path)
            except Exception:
                pass

        if self.image and self.image.name and (not self.image_url or self.image_url.endswith('pickle_default.png')):
            clean_name = self.image.name.lstrip('/\\').replace('\\', '/')
            new_url = f"/media/{clean_name}"
            if self.image_url != new_url:
                Product.objects.filter(pk=self.pk).update(image_url=new_url)
                self.image_url = new_url

        try:
            from django.core.cache import cache
            if self.pk:
                cache.delete(f"pkp_prod_img_{self.pk}")
            cache.delete("pkp_home_catalog_v1")
        except Exception:
            pass

        # Auto-track Price History
        try:
            from dashboard.models import PriceHistory
            from decimal import Decimal

            if is_new and self.price_bdt is not None:
                PriceHistory.objects.create(
                    product=self,
                    old_price=self.price_bdt,
                    new_price=self.price_bdt,
                    old_original_price=self.original_price_bdt,
                    new_original_price=self.original_price_bdt,
                    change_type='INITIAL',
                    reason=getattr(self, '_price_change_reason', '') or 'Initial Catalog Price',
                    notes=getattr(self, '_price_notes', ''),
                    changed_by=getattr(self, '_price_changed_by', None)
                )
            elif old_price is not None and self.price_bdt is not None:
                price_changed = Decimal(str(old_price)) != Decimal(str(self.price_bdt))
                orig_changed = (old_orig_price is None and self.original_price_bdt is not None) or \
                               (old_orig_price is not None and self.original_price_bdt is None) or \
                               (old_orig_price is not None and self.original_price_bdt is not None and Decimal(str(old_orig_price)) != Decimal(str(self.original_price_bdt)))

                if price_changed or orig_changed:
                    ch_type = 'INCREASE' if Decimal(str(self.price_bdt)) > Decimal(str(old_price)) else ('DECREASE' if Decimal(str(self.price_bdt)) < Decimal(str(old_price)) else 'INCREASE')
                    PriceHistory.objects.create(
                        product=self,
                        old_price=old_price,
                        new_price=self.price_bdt,
                        old_original_price=old_orig_price,
                        new_original_price=self.original_price_bdt,
                        change_type=ch_type,
                        reason=getattr(self, '_price_change_reason', '') or 'Price revised in Inventory / Catalog',
                        notes=getattr(self, '_price_notes', ''),
                        changed_by=getattr(self, '_price_changed_by', None)
                    )
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Failed to record PriceHistory: {e}")

    @property
    def stock_value(self):
        """Total monetary value (BDT) of current physical stock for this product."""
        return (self.stock_count or 0) * (self.price_bdt or 0)

    @property
    def is_available_in_stock(self):
        """True if the item is physically in stock and ready to pack immediately."""
        return self.is_in_stock and self.stock_count > 0

    @property
    def is_preorder(self):
        """True when visible product has 0 stock and Pre-Order is enabled."""
        return bool(self.is_in_stock and self.stock_count <= 0 and self.allow_preorder)

    @property
    def is_preorder_mode(self):
        return bool(self.is_in_stock and self.stock_count <= 0 and self.allow_preorder)

    @property
    def is_stock_out_blocked(self):
        """True when product is hidden OR has 0 stock with Stock Out mode enabled (allow_preorder=False)."""
        return bool((not self.is_in_stock) or (self.stock_count <= 0 and not self.allow_preorder))

    @property
    def total_sold(self):
        """Total jars sold so far across all confirmed/delivered customer orders."""
        if hasattr(self, '_computed_sold'):
            return self._computed_sold
        if not hasattr(self, '_cached_sold'):
            self._cached_sold = self.order_items.filter(
                order__is_deleted=False
            ).filter(
                models.Q(order__order_status__in=['CONFIRMED', 'PACKING', 'OUT_FOR_DELIVERY', 'DELIVERED']) | models.Q(order__payment_status='PAID')
            ).aggregate(models.Sum('quantity'))['quantity__sum'] or 0
        return self._cached_sold

    @total_sold.setter
    def total_sold(self, value):
        self._computed_sold = value

    @property
    def ordered_demand_count(self):
        """Total quantity demanded across unconfirmed PENDING orders (stock is deducted upon CONFIRMED)."""
        if hasattr(self, '_computed_demand'):
            return self._computed_demand
        if not hasattr(self, '_cached_demand'):
            self._cached_demand = self.order_items.filter(
                order__is_deleted=False,
                order__order_status='PENDING'
            ).aggregate(models.Sum('quantity'))['quantity__sum'] or 0
        return self._cached_demand

    @property
    def needed_stock(self):
        """Exact quantity deficit needed according to active customer orders."""
        if hasattr(self, '_computed_needed'):
            return self._computed_needed
        return max(0, self.ordered_demand_count - self.stock_count)

    @property
    def is_low_stock(self):
        """True if there is an active order shortage, stock is 0, or stock is at/below min_stock_threshold."""
        if hasattr(self, '_computed_is_low'):
            return self._computed_is_low
        threshold = self.min_stock_threshold if self.min_stock_threshold is not None else 15
        return self.needed_stock > 0 or self.stock_count == 0 or self.stock_count <= threshold

    @property
    def is_critical_stock(self):
        """True if there are active customer orders waiting but physical stock is 0."""
        if hasattr(self, '_computed_is_crit'):
            return self._computed_is_crit
        return self.stock_count == 0 and self.ordered_demand_count > 0

    @property
    def stock_percentage(self):
        if self.ordered_demand_count > 0:
            pct = round((self.stock_count / self.ordered_demand_count) * 100)
            return min(100, max(0, pct))
        return 100 if self.stock_count > 0 else 0


    @property
    def discount_percent(self):
        if self.original_price_bdt and self.original_price_bdt > self.price_bdt:
            saving = self.original_price_bdt - self.price_bdt
            return round((saving / self.original_price_bdt) * 100)
        return 0

    @property
    def discount_amount(self):
        if self.original_price_bdt and self.original_price_bdt > self.price_bdt:
            return self.original_price_bdt - self.price_bdt
        return 0

    @property
    def average_rating(self):
        if hasattr(self, '_annotated_avg_rating'):
            return self._annotated_avg_rating
        approved = self.reviews.filter(is_approved=True)
        if approved.exists():
            avg = approved.aggregate(models.Avg('rating'))['rating__avg']
            return round(avg, 1) if avg else self.crunch_rating
        return self.crunch_rating

    @property
    def catalog_id(self):
        """
        Unique Product Content ID / SKU for Meta Commerce Manager Catalog (e.g. JAR-1).
        Sequentially maps live store products starting from 1 to 16.
        """
        if self.id in CATALOG_ID_MAP:
            return CATALOG_ID_MAP[self.id]
        if self.id is not None:
            return f"JAR-{self.id}"
        return ""

    @classmethod
    def get_by_catalog_id(cls, catalog_id):
        rev_map = {v: k for k, v in CATALOG_ID_MAP.items()}
        if catalog_id in rev_map:
            return cls.objects.filter(id=rev_map[catalog_id]).first()
        if isinstance(catalog_id, str) and catalog_id.startswith('JAR-'):
            try:
                pk = int(catalog_id.replace('JAR-', ''))
                return cls.objects.filter(id=pk).first()
            except ValueError:
                pass
        return None

    @property
    def reviews_count(self):
        if hasattr(self, '_annotated_reviews_count'):
            return self._annotated_reviews_count
        return self.reviews.filter(is_approved=True).count()

    @staticmethod
    def _ensure_webp_sibling(local_path, max_size=640, quality=82):
        """Auto-generate an optimized WebP sibling for oversized JPEG/PNG product images."""
        try:
            root_p, ext_p = os.path.splitext(local_path)
            if ext_p.lower() not in ('.jpg', '.jpeg', '.png') or not os.path.isfile(local_path):
                return None
            webp_path = f"{root_p}.webp"
            if os.path.exists(webp_path):
                return webp_path
            from PIL import Image, ImageOps
            with Image.open(local_path) as img:
                img = ImageOps.exif_transpose(img)
                if img.mode not in ('RGB', 'RGBA'):
                    img = img.convert('RGBA' if 'A' in img.getbands() else 'RGB')
                resampling = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', Image.LANCZOS)
                if img.width > max_size or img.height > max_size:
                    img.thumbnail((max_size, max_size), resampling)
                img.save(webp_path, 'WEBP', quality=quality, method=4)
            return webp_path if os.path.exists(webp_path) else None
        except Exception:
            return None

    @property
    def primary_image_url(self):
        cache_key = f"pkp_prod_img_{self.pk}" if self.pk else None
        if cache_key:
            try:
                from django.core.cache import cache
                cached_url = cache.get(cache_key)
                if cached_url:
                    return cached_url
            except Exception:
                pass

        candidates = []

        # 1. Image field candidates (strictly in main products/ folder)
        if self.image and self.image.name:
            clean_name = self.image.name.lstrip('/\\').replace('\\', '/')
            if not clean_name.startswith('products/'):
                clean_name = f"products/{os.path.basename(clean_name)}"
            candidates.append(clean_name)
            candidates.append(clean_name.replace('-', '_'))
            candidates.append(clean_name.replace('_', '-'))

            # Strip Django random upload suffix (e.g. pickled_bell_peppers_4C5nLGI.webp -> pickled_bell_peppers.webp)
            base_file = os.path.basename(clean_name)
            root_name, ext = os.path.splitext(base_file)
            clean_root = re.sub(r'_[a-zA-Z0-9]{5,12}$', '', root_name)
            if clean_root != root_name:
                candidates.append(f"products/{clean_root}{ext}")
                candidates.append(f"products/{clean_root.replace('-', '_')}{ext}")
                candidates.append(f"products/{clean_root.replace('_', '-')}{ext}")

        # 2. image_url field candidates
        if self.image_url and self.image_url.strip():
            raw_url = self.image_url.strip()
            # Do NOT treat default placeholder as a real product image
            if not raw_url.endswith('pickle_default.png'):
                if raw_url.startswith('/media/'):
                    rel_path = raw_url.replace('/media/', '').split('?')[0].lstrip('/\\').replace('\\', '/')
                    if not rel_path.startswith('products/'):
                        rel_path = f"products/{os.path.basename(rel_path)}"
                    candidates.append(rel_path)
                    candidates.append(rel_path.replace('-', '_'))
                    candidates.append(rel_path.replace('_', '-'))
                elif raw_url.startswith('http://') or raw_url.startswith('https://') or raw_url.startswith('/static/'):
                    return raw_url

        # 3. Fallback: Slug and name matching directly in main products/ folder
        slug_bases = []
        if self.slug:
            slug_bases.append(self.slug.replace('-', '_'))
            slug_bases.append(self.slug.replace('_', '-'))
        if self.name:
            from django.utils.text import slugify
            name_slug = slugify(self.name)
            slug_bases.append(name_slug.replace('-', '_'))
            slug_bases.append(name_slug.replace('_', '-'))

        for base in slug_bases:
            for ext in ['.webp', '.jpg', '.png', '.jpeg']:
                candidates.append(f"products/{base}{ext}")

        # Prefer .webp sibling first for every candidate (huge speed & PageSpeed LCP win)
        prioritized = []
        for rel_path in candidates:
            root_p, ext_p = os.path.splitext(rel_path)
            if ext_p.lower() != '.webp':
                prioritized.append(f"{root_p}.webp")
            prioritized.append(rel_path)

        # Check each candidate on disk in the main products folder
        resolved_url = None
        for rel_path in prioritized:
            try:
                local_path = os.path.join(settings.MEDIA_ROOT, rel_path.replace('/', os.sep))
                if os.path.exists(local_path):
                    root_p, ext_p = os.path.splitext(rel_path)
                    if ext_p.lower() in ('.jpg', '.jpeg', '.png'):
                        webp_disk = self._ensure_webp_sibling(local_path)
                        if webp_disk and os.path.exists(webp_disk):
                            ts = int(os.path.getmtime(webp_disk))
                            clean_rel = f"{root_p}.webp".replace('\\', '/')
                            resolved_url = f"/media/{clean_rel}?v={ts}"
                            break
                    ts = int(os.path.getmtime(local_path))
                    clean_rel = rel_path.replace('\\', '/')
                    resolved_url = f"/media/{clean_rel}?v={ts}"
                    break
            except Exception:
                pass

        if resolved_url:
            if cache_key:
                try:
                    from django.core.cache import cache
                    cache.set(cache_key, resolved_url, 300)
                except Exception:
                    pass
            return resolved_url

        # Fallbacks if file-on-disk check cannot be completed
        if self.image_url and self.image_url.strip() and not self.image_url.strip().endswith('pickle_default.png'):
            return self.image_url.strip()
        if self.image and self.image.name:
            return self.image.url
        if self.slug:
            return f"/media/products/{self.slug.replace('-', '_')}.webp"

        return "/static/images/pickle_default.png"

    def __str__(self):
        return f"{self.name} ({self.jar_weight_grams}g) - ৳{self.price_bdt}"


class ActiveOrderManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class AllOrderManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset()


class TrashOrderManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=True)


import math
from decimal import Decimal


def detect_dhaka_and_city(address: str) -> tuple:
    """
    Auto-detects whether the delivery address is Inside Dhaka City or Outside Dhaka,
    and infers the city/district name.
    """
    addr = (address or '').lower()
    dhaka_keywords = [
        'dhaka', 'ঢাকা', 'dhanmondi', 'ধানমন্ডি', 'gulshan', 'গুলশান', 'banani', 'বনানী', 
        'uttara', 'উত্তরা', 'mirpur', 'মিরপুর', 'mohammadpur', 'মোহাম্মদপুর', 'motijheel', 'মতিঝিল',
        'bashundhara', 'বসুন্ধরা', 'badda', 'বাড্ডা', 'rampura', 'রামপুরা', 'khilgaon', 'খিলগাঁও',
        'malibagh', 'মালিবাগ', 'shantinagar', 'শান্তিনগর', 'farmgate', 'ফার্মগেট', 'tejgaon', 'তেজগাঁও',
        'kawran bazar', 'কারওয়ান বাজার', 'karwan bazar', 'old dhaka', 'পুরান ঢাকা', 'lalbagh', 'লালবাগ',
        'wari', 'ওয়ারী', 'chawkbazar', 'চকবাজার', 'keraniganj', 'কেরানীগঞ্জ', 'savar', 'সাভার',
        'jatrabari', 'যাত্রাবাড়ী', 'demra', 'ডেমরা', 'kamrangirchar', 'কামরাঙ্গীরচর', 'aftabnagar', 'আফতাবনগর',
        'nikunja', 'নিকুঞ্জ', 'baridhara', 'বারিধারা', 'cantonment', 'ক্যান্টনমেন্ট', 'banasree', 'বনশ্রী',
        'moghbazar', 'মগবাজার', 'panthapath', 'পান্থপথ', 'azimpur', 'আজিমপুর', 'new market', 'নিউ মার্কেট',
        'elephant road', 'এলিফ্যান্ট রোড', 'green road', 'গ্রীন রোড', 'shyamoli', 'শ্যামলী', 'kalyanpur', 'কল্যাণপুর',
        'adabor', 'আদাবর', 'pallabi', 'পল্লবী', 'kafrul', 'কাফরুল', 'shahbagh', 'শাহবাগ', 'paltan', 'পল্টন',
        'sutrapur', 'সূত্রাপুর', 'gandaria', 'গেন্ডারিয়া', 'kotwali', 'কোতোয়ালী', 'hazaribagh', 'হাজারীবাগ',
        'tongi', 'টঙ্গী', 'gazipur', 'গাজীপুর', 'narayanganj', 'নারায়ণগঞ্জ', 'dohar', 'দোহার', 'dhamrai', 'ধামরাই',
        'nawabganj', 'নবাবগঞ্জ', 'keranigang', 'কেরানিগঞ্জ'
    ]
    if any(k in addr for k in dhaka_keywords):
        return 'INSIDE_DHAKA', 'Dhaka'
    
    districts = {
        'chittagong': 'Chattogram', 'chattogram': 'Chattogram', 'চট্টগ্রাম': 'Chattogram', 'ctg': 'Chattogram',
        'sylhet': 'Sylhet', 'সিলেট': 'Sylhet',
        'rajshahi': 'Rajshahi', 'রাজশাহী': 'Rajshahi',
        'khulna': 'Khulna', 'খুলনা': 'Khulna',
        'barisal': 'Barishal', 'barishal': 'Barishal', 'বরিশাল': 'Barishal',
        'rangpur': 'Rangpur', 'রংপুর': 'Rangpur',
        'mymensingh': 'Mymensingh', 'ময়মনসিংহ': 'Mymensingh',
        'comilla': 'Cumilla', 'cumilla': 'Cumilla', 'কুমিল্লা': 'Cumilla',
        'cox': "Cox's Bazar", 'কক্সবাজার': "Cox's Bazar",
        'bogura': 'Bogura', 'bogra': 'Bogura', 'বগুড়া': 'Bogura',
        'jashore': 'Jashore', 'jessore': 'Jashore', 'যশোর': 'Jashore',
        'feni': 'Feni', 'ফেনী': 'Feni',
        'noakhali': 'Noakhali', 'নোয়াখালী': 'Noakhali',
        'tangail': 'Tangail', 'টাঙ্গাইল': 'Tangail',
        'pabna': 'Pabna', 'পাবনা': 'Pabna',
        'kushtia': 'Kushtia', 'কুষ্টিয়া': 'Kushtia',
        'faridpur': 'Faridpur', 'ফরিদপুর': 'Faridpur',
        'dinajpur': 'Dinajpur', 'দিনাজপুর': 'Dinajpur',
        'brahmanbaria': 'Brahmanbaria', 'ব্রাহ্মণবাড়িয়া': 'Brahmanbaria',
        'kishoreganj': 'Kishoreganj', 'কিশোরগঞ্জ': 'Kishoreganj',
        'manikganj': 'Manikganj', 'মানিকগঞ্জ': 'Manikganj',
        'munshiganj': 'Munshiganj', 'মুন্সীগঞ্জ': 'Munshiganj',
        'narsingdi': 'Narsingdi', 'নরসিংদী': 'Narsingdi',
        'sirajganj': 'Sirajganj', 'সিরাজগঞ্জ': 'Sirajganj',
        'natore': 'Natore', 'নাটোর': 'Natore',
        'naogaon': 'Naogaon', 'নওগাঁ': 'Naogaon',
        'chapainawabganj': 'Chapainawabganj', 'চাঁপাইনবাবগঞ্জ': 'Chapainawabganj',
        'bagerhat': 'Bagerhat', 'বাগেরহাট': 'Bagerhat',
        'satkhira': 'Satkhira', 'সাতক্ষীরা': 'Satkhira',
        'jhenaidah': 'Jhenaidah', 'ঝিনাইদহ': 'Jhenaidah',
        'magura': 'Magura', 'মাগুরা': 'Magura',
        'narail': 'Narail', 'নড়াইল': 'Narail',
        'chuadanga': 'Chuadanga', 'চুয়াডাঙ্গা': 'Chuadanga',
        'meherpur': 'Meherpur', 'মেহেরপুর': 'Meherpur',
        'patuakhali': 'Patuakhali', 'পটুয়াখালী': 'Patuakhali',
        'bhola': 'Bhola', 'ভোলা': 'Bhola',
        'pirojpur': 'Pirojpur', 'পিরোজপুর': 'Pirojpur',
        'barguna': 'Barguna', 'বরগুনা': 'Barguna',
        'jhalokati': 'Jhalokati', 'ঝালকাঠি': 'Jhalokati',
        'sunamganj': 'Sunamganj', 'সুনামগঞ্জ': 'Sunamganj',
        'habiganj': 'Habiganj', 'হবিগঞ্জ': 'Habiganj',
        'moulvibazar': 'Moulvibazar', 'মৌলভীবাজার': 'Moulvibazar',
        'gaibandha': 'Gaibandha', 'গাইবান্ধা': 'Gaibandha',
        'kurigram': 'Kurigram', 'কুড়িগ্রাম': 'Kurigram',
        'lalmonirhat': 'Lalmonirhat', 'লালমনিরহাট': 'Lalmonirhat',
        'nilphamari': 'Nilphamari', 'নীলফামারী': 'Nilphamari',
        'panchagarh': 'Panchagarh', 'পঞ্চগড়': 'Panchagarh',
        'thakurgaon': 'Thakurgaon', 'ঠাকুরগাঁও': 'Thakurgaon',
        'jamalpur': 'Jamalpur', 'জামালপুর': 'Jamalpur',
        'sherpur': 'Sherpur', 'শেরপুর': 'Sherpur',
        'netrokona': 'Netrokona', 'নেত্রকোণা': 'Netrokona',
        'chandpur': 'Chandpur', 'চাঁদপুর': 'Chandpur',
        'lakshmipur': 'Lakshmipur', 'লক্ষ্মীপুর': 'Lakshmipur',
        'khagrachhari': 'Khagrachhari', 'খাগড়াছড়ি': 'Khagrachhari',
        'rangamati': 'Rangamati', 'রাঙ্গামাটি': 'Rangamati',
        'bandarban': 'Bandarban', 'বান্দরবান': 'Bandarban'
    }
    for k, dist_name in districts.items():
        if k in addr:
            return 'OUTSIDE_DHAKA', dist_name
            
    return 'OUTSIDE_DHAKA', 'Outside Dhaka'


class PromotionSetting(models.Model):
    APPLY_MODE_CHOICES = [
        ('EXACT', 'Exactly Minimum Jars (e.g. exactly 2 jars)'),
        ('AT_LEAST', 'Minimum Jars or More (e.g. 2 or more jars)'),
    ]

    is_active = models.BooleanField(default=True, help_text="Master switch to activate or pause store promotions.")
    campaign_name = models.CharField(max_length=200, default="Special Seasonal Offer", help_text="Campaign name for dashboard reference.")
    
    # 1. Hero & Menu Badges
    hero_badge_text = models.CharField(max_length=255, default="🎁 2 Jars Flat ৳100 OFF", blank=True, help_text="Badge text displayed in Hero section and menu.")
    hero_badge_enabled = models.BooleanField(default=True, help_text="Show badge in Hero section.")

    # 2. Announcement Bar
    announcement_bar_text = models.CharField(max_length=300, default="🎁 2 Jars Flat ৳50 OFF • 🚚 Inside Dhaka ৳80 & Outside Dhaka ৳130!", blank=True, help_text="Header announcement text.")
    announcement_bar_enabled = models.BooleanField(default=True, help_text="Show top announcement bar.")

    # 3. Bundle / Volume Discount
    bundle_discount_enabled = models.BooleanField(default=True, help_text="Enable multi-jar bundle discount.")
    bundle_min_jars = models.PositiveIntegerField(default=2, help_text="Number of jars needed to trigger discount.")
    bundle_discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('100.00'), help_text="Discount amount in ৳.")
    bundle_discount_label = models.CharField(max_length=200, default="2-Jar Flat ৳100 OFF", blank=True, help_text="Discount breakdown label.")
    bundle_apply_mode = models.CharField(max_length=20, choices=APPLY_MODE_CHOICES, default='EXACT', help_text="Apply discount on exact quantity or minimum threshold.")

    # 4. Delivery Rules (Zone-wise + Per-Jar Extra Support)
    inside_dhaka_delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('80.00'), help_text="Base delivery fee Inside Dhaka City (৳).")
    inside_dhaka_extra_per_jar = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), help_text="Extra delivery fee per additional jar Inside Dhaka starting from extra_jar_start_from (৳).")
    inside_dhaka_delivery_days = models.CharField(max_length=60, default="2–3 Days", help_text="Estimated delivery time Inside Dhaka (e.g. '2–3 Days' or '5–7 Days').")
    outside_dhaka_delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('130.00'), help_text="Base delivery fee Outside Dhaka / Nationwide (৳).")
    outside_dhaka_extra_per_jar = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), help_text="Extra delivery fee per additional jar Outside Dhaka starting from extra_jar_start_from (৳).")
    outside_dhaka_delivery_days = models.CharField(max_length=60, default="3–5 Days", help_text="Estimated delivery time Outside Dhaka (e.g. '3–5 Days' or '7–10 Days').")
    extra_jar_start_from = models.PositiveIntegerField(default=5, help_text="Jar number from which extra per-jar delivery charge starts (e.g. 5 means 1–4 jars have 0 extra charge; 5th jar adds 1x extra).")
    standard_delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('130.00'), help_text="Fallback / nationwide standard delivery fee.")
    free_delivery_enabled = models.BooleanField(default=False, help_text="Enable free delivery on threshold.")
    free_delivery_min_jars = models.PositiveIntegerField(default=4, help_text="Jar count needed for free delivery.")
    free_delivery_apply_mode = models.CharField(
        max_length=20,
        choices=APPLY_MODE_CHOICES,
        default='EXACT',
        help_text="Apply free delivery on exact jar count (e.g. exact 4 jars) or minimum threshold (e.g. 4+ jars).",
    )
    delivery_notice_text = models.CharField(max_length=255, default="", blank=True, help_text="Optional custom delivery notice note (leave blank to auto-generate dynamically from rates).")

    # 5. Advance Payment Offer
    advance_payment_discount_enabled = models.BooleanField(default=True, help_text="Enable extra percentage discount on advance payment (bKash/Nagad).")
    advance_payment_discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('5.00'), help_text="Percentage discount on subtotal for advance payments.")
    advance_payment_discount_label = models.CharField(max_length=200, default="5% Advance Payment OFF", blank=True, help_text="Discount breakdown label for advance payment.")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Promotion & Offer Setting"
        verbose_name_plural = "Promotion & Offer Settings"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._orig_std_fee = self.__dict__.get('standard_delivery_fee')
        self._orig_in_fee = self.__dict__.get('inside_dhaka_delivery_fee')
        self._orig_out_fee = self.__dict__.get('outside_dhaka_delivery_fee')

    def __str__(self):
        return f"{self.campaign_name} ({'Active' if self.is_active else 'Disabled'})"

    @staticmethod
    def _fmt_bdt(val) -> str:
        try:
            d = Decimal(str(val or '0'))
            return str(int(d)) if d == d.to_integral() else f"{d:.2f}".rstrip('0').rstrip('.')
        except Exception:
            return str(val or '0')

    @property
    def is_uniform_flat_delivery(self) -> bool:
        in_fee = Decimal(str(self.inside_dhaka_delivery_fee or 0))
        out_fee = Decimal(str(self.outside_dhaka_delivery_fee or 0))
        in_ext = Decimal(str(self.inside_dhaka_extra_per_jar or 0))
        out_ext = Decimal(str(self.outside_dhaka_extra_per_jar or 0))
        return in_fee == out_fee and in_ext == Decimal('0') and out_ext == Decimal('0')

    @staticmethod
    def _ordinal(n: int) -> str:
        n = int(n or 5)
        if 10 <= (n % 100) <= 20:
            suffix = 'th'
        else:
            suffix = {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
        return f"{n}{suffix}"

    def _format_extra_note(self, extra: Decimal, short: bool = False) -> str:
        start_jar = max(2, int(self.extra_jar_start_from or 5))
        ext_str = self._fmt_bdt(extra)
        if start_jar <= 2:
            return f"+৳{ext_str}/extra jar"
        ord_str = self._ordinal(start_jar)
        return f"+৳{ext_str}/jar from {ord_str}" if short else f"+৳{ext_str}/jar from {ord_str} jar"

    @property
    def inside_dhaka_rate_summary(self) -> str:
        base = Decimal(str(self.inside_dhaka_delivery_fee or 0))
        extra = Decimal(str(self.inside_dhaka_extra_per_jar or 0))
        if base <= Decimal('0') and extra <= Decimal('0'):
            return "FREE"
        if extra > Decimal('0'):
            return f"৳{self._fmt_bdt(base)} ({self._format_extra_note(extra)})"
        return f"Flat ৳{self._fmt_bdt(base)}"

    @property
    def outside_dhaka_rate_summary(self) -> str:
        base = Decimal(str(self.outside_dhaka_delivery_fee or 0))
        extra = Decimal(str(self.outside_dhaka_extra_per_jar or 0))
        if base <= Decimal('0') and extra <= Decimal('0'):
            return "FREE"
        if extra > Decimal('0'):
            return f"৳{self._fmt_bdt(base)} ({self._format_extra_note(extra)})"
        return f"Flat ৳{self._fmt_bdt(base)}"

    @staticmethod
    def _normalize_eta_text(raw_val: str, fallback: str) -> str:
        val = str(raw_val or '').strip()
        if not val:
            return fallback
        if not any(ch.isalpha() for ch in val):
            return f"{val} Days"
        return val

    @property
    def dhaka_eta_display(self) -> str:
        return self._normalize_eta_text(self.inside_dhaka_delivery_days, "2–3 Days")

    @property
    def outside_eta_display(self) -> str:
        return self._normalize_eta_text(self.outside_dhaka_delivery_days, "3–5 Days")

    @property
    def dhaka_eta_lower(self) -> str:
        return self.dhaka_eta_display.lower()

    @property
    def outside_eta_lower(self) -> str:
        return self.outside_eta_display.lower()

    @property
    def dhaka_eta_compact(self) -> str:
        import re
        return re.sub(r'\s*days?\b', 'd', self.dhaka_eta_display, flags=re.IGNORECASE)

    @property
    def outside_eta_compact(self) -> str:
        import re
        return re.sub(r'\s*days?\b', 'd', self.outside_eta_display, flags=re.IGNORECASE)

    @property
    def combined_eta_range(self) -> str:
        import re
        d_disp = self.dhaka_eta_display
        o_disp = self.outside_eta_display
        if d_disp.lower() == o_disp.lower():
            return d_disp
        d_nums = re.findall(r'\d+', d_disp)
        o_nums = re.findall(r'\d+', o_disp)
        if d_nums and o_nums and 'day' in d_disp.lower() and 'day' in o_disp.lower():
            low = min(int(d_nums[0]), int(o_nums[0]))
            high = max(int(d_nums[-1]), int(o_nums[-1]))
            return f"{low}–{high} Days" if low != high else f"{low} Days"
        return f"Dhaka {d_disp} / Outside {o_disp}"

    @property
    def short_delivery_badge(self) -> str:
        if self.is_uniform_flat_delivery:
            base = Decimal(str(self.inside_dhaka_delivery_fee or 0))
            if base <= Decimal('0'):
                return "FREE Nationwide Delivery"
            return f"Nationwide Flat ৳{self._fmt_bdt(base)}"
        in_dec = Decimal(str(self.inside_dhaka_delivery_fee or 0))
        out_dec = Decimal(str(self.outside_dhaka_delivery_fee or 0))
        in_ext = Decimal(str(self.inside_dhaka_extra_per_jar or 0))
        out_ext = Decimal(str(self.outside_dhaka_extra_per_jar or 0))
        in_b = self._fmt_bdt(in_dec)
        out_b = self._fmt_bdt(out_dec)
        if in_dec == out_dec and in_ext == out_ext and in_ext > Decimal('0'):
            return f"Nationwide ৳{in_b} ({self._format_extra_note(in_ext, short=True)})"
        in_part = f"Dhaka ৳{in_b} ({self._format_extra_note(in_ext, short=True)})" if in_ext > Decimal('0') else f"Dhaka ৳{in_b}"
        out_part = f"Outside ৳{out_b} ({self._format_extra_note(out_ext, short=True)})" if out_ext > Decimal('0') else f"Outside ৳{out_b}"
        return f"{in_part} • {out_part}"

    @property
    def free_delivery_qty_text(self) -> str:
        target = max(1, int(self.free_delivery_min_jars or 4))
        if self.free_delivery_apply_mode == 'EXACT':
            return f"exact {target} jar{'s' if target != 1 else ''}"
        return f"{target}+ jars"

    @property
    def free_delivery_short_qty(self) -> str:
        target = max(1, int(self.free_delivery_min_jars or 4))
        if self.free_delivery_apply_mode == 'EXACT':
            return f"Exact {target} Jar{'s' if target != 1 else ''}"
        return f"{target}+ Jars"

    def is_free_delivery_qualified(self, total_items: int) -> bool:
        if not self.is_active or not self.free_delivery_enabled:
            return False
        qty = int(total_items or 0)
        if qty <= 0:
            return False
        target = max(1, int(self.free_delivery_min_jars or 4))
        if self.free_delivery_apply_mode == 'EXACT':
            return qty == target
        return qty >= target

    @property
    def auto_delivery_notice(self) -> str:
        if self.is_uniform_flat_delivery:
            base = Decimal(str(self.inside_dhaka_delivery_fee or 0))
            core = "FREE nationwide delivery across Bangladesh." if base <= Decimal('0') else f"Flat ৳{self._fmt_bdt(base)} nationwide delivery across Bangladesh."
        else:
            in_part = f"Inside Dhaka {self.inside_dhaka_rate_summary.replace('Flat ', '')}"
            out_part = f"Outside Dhaka {self.outside_dhaka_rate_summary.replace('Flat ', '')}"
            core = f"{in_part} • {out_part}."
        if self.is_active and self.free_delivery_enabled:
            return f"{core} FREE delivery on {self.free_delivery_qty_text}!"
        return core

    @property
    def effective_delivery_notice(self) -> str:
        raw = (self.delivery_notice_text or '').strip()
        # Ignore legacy hardcoded "Flat ৳150 nationwide" text when zone rates differ
        if raw and not (not self.is_uniform_flat_delivery and 'flat ৳150 nationwide' in raw.lower()):
            return raw
        return self.auto_delivery_notice

    @classmethod
    def get_settings(cls):
        try:
            obj = cls.objects.first()
            if not obj:
                obj = cls.objects.create()
            return obj
        except Exception:
            return cls()

    def get_discount_label(self) -> str:
        """
        Dynamically returns the discount label ensuring the displayed amount 
        always matches bundle_discount_amount.
        """
        amount_int = int(self.bundle_discount_amount) if self.bundle_discount_amount == int(self.bundle_discount_amount) else f"{self.bundle_discount_amount:.2f}"
        
        if not self.bundle_discount_label:
            return f"{self.bundle_min_jars}-Jar Flat ৳{amount_int} OFF"
        
        import re
        if re.search(r'৳\s*\d+', self.bundle_discount_label):
            return re.sub(r'৳\s*\d+', f"৳{amount_int}", self.bundle_discount_label)
        
        return self.bundle_discount_label

    def get_advance_payment_label(self) -> str:
        pct = self.advance_payment_discount_percent or Decimal('0.00')
        pct_str = str(int(pct)) if pct == int(pct) else f"{pct:.2f}".rstrip('0').rstrip('.')
        if not self.advance_payment_discount_label:
            return f"{pct_str}% Advance Payment OFF"
        import re
        if re.search(r'\d+(?:\.\d+)?\s*%', self.advance_payment_discount_label):
            return re.sub(r'\d+(?:\.\d+)?\s*%', f"{pct_str}%", self.advance_payment_discount_label)
        return self.advance_payment_discount_label

    def save(self, *args, **kwargs):
        import re
        # Backward compatibility: if caller only updated standard_delivery_fee in code/tests, mirror to zone fees
        std_changed = self._orig_std_fee is not None and Decimal(str(self.standard_delivery_fee or 0)) != Decimal(str(self._orig_std_fee or 0))
        in_changed = self._orig_in_fee is not None and Decimal(str(self.inside_dhaka_delivery_fee or 0)) != Decimal(str(self._orig_in_fee or 0))
        out_changed = self._orig_out_fee is not None and Decimal(str(self.outside_dhaka_delivery_fee or 0)) != Decimal(str(self._orig_out_fee or 0))
        if std_changed and not in_changed and not out_changed:
            self.inside_dhaka_delivery_fee = self.standard_delivery_fee
            self.outside_dhaka_delivery_fee = self.standard_delivery_fee
        else:
            self.standard_delivery_fee = self.outside_dhaka_delivery_fee

        if self.bundle_discount_amount > Decimal('0.00'):
            amount_int = int(self.bundle_discount_amount) if self.bundle_discount_amount == int(self.bundle_discount_amount) else f"{self.bundle_discount_amount:.0f}"
            if self.bundle_discount_label and re.search(r'৳\s*\d+', self.bundle_discount_label):
                self.bundle_discount_label = re.sub(r'৳\s*\d+', f"৳{amount_int}", self.bundle_discount_label)
            elif not self.bundle_discount_label:
                self.bundle_discount_label = f"{self.bundle_min_jars}-Jar Flat ৳{amount_int} OFF"
        if self.advance_payment_discount_percent > Decimal('0.00'):
            pct = self.advance_payment_discount_percent
            pct_str = str(int(pct)) if pct == int(pct) else f"{pct:.2f}".rstrip('0').rstrip('.')
            if self.advance_payment_discount_label and re.search(r'\d+(?:\.\d+)?\s*%', self.advance_payment_discount_label):
                self.advance_payment_discount_label = re.sub(r'\d+(?:\.\d+)?\s*%', f"{pct_str}%", self.advance_payment_discount_label)
            elif not self.advance_payment_discount_label:
                self.advance_payment_discount_label = f"{pct_str}% Advance Payment OFF"
        super().save(*args, **kwargs)
        self._orig_std_fee = self.standard_delivery_fee
        self._orig_in_fee = self.inside_dhaka_delivery_fee
        self._orig_out_fee = self.outside_dhaka_delivery_fee

    def calculate_advance_payment_discount(self, subtotal: Decimal = Decimal('0.00'), payment_method: str = 'COD') -> Decimal:
        method = (payment_method or 'COD').strip().upper()
        if (
            not self.is_active
            or not self.advance_payment_discount_enabled
            or (self.advance_payment_discount_percent or Decimal('0.00')) <= Decimal('0.00')
            or method == 'COD'
        ):
            return Decimal('0.00')
        from decimal import ROUND_HALF_UP
        subtotal_dec = Decimal(str(subtotal or '0.00'))
        discount = (subtotal_dec * Decimal(str(self.advance_payment_discount_percent))) / Decimal('100.00')
        return min(subtotal_dec, discount).quantize(Decimal('1'), rounding=ROUND_HALF_UP)

    def calculate_discount(self, total_items: int, subtotal: Decimal = Decimal('0.00')) -> Decimal:
        if not self.is_active or not self.bundle_discount_enabled or self.bundle_discount_amount <= Decimal('0.00'):
            return Decimal('0.00')
        if self.bundle_apply_mode == 'EXACT':
            if total_items == self.bundle_min_jars:
                return self.bundle_discount_amount
        else:
            if total_items >= self.bundle_min_jars:
                return self.bundle_discount_amount
        return Decimal('0.00')

    def calculate_delivery_fee(self, total_items: int = 1, weight_grams: int = 600, zone: str = 'INSIDE_DHAKA') -> Decimal:
        qty = max(1, int(total_items or 1))
        if self.is_free_delivery_qualified(qty):
            return Decimal('0.00')
        norm_zone = str(zone or 'INSIDE_DHAKA').strip().upper()
        start_jar = max(2, int(self.extra_jar_start_from or 5))
        extra_jars = max(0, qty - (start_jar - 1))
        if norm_zone in ('INSIDE_DHAKA', 'DHAKA', 'DHAKA_CITY'):
            base = self.inside_dhaka_delivery_fee if self.inside_dhaka_delivery_fee is not None else self.standard_delivery_fee
            extra = self.inside_dhaka_extra_per_jar or Decimal('0.00')
        else:
            base = self.outside_dhaka_delivery_fee if self.outside_dhaka_delivery_fee is not None else self.standard_delivery_fee
            extra = self.outside_dhaka_extra_per_jar or Decimal('0.00')
        fee = Decimal(str(base or '0.00')) + (Decimal(str(extra or '0.00')) * Decimal(extra_jars))
        return max(Decimal('0.00'), fee.quantize(Decimal('0.01')))


def calculate_pathao_delivery_fee(weight_grams: int = 600, zone: str = 'INSIDE_DHAKA', total_items: int = 1) -> Decimal:
    """
    Standard Delivery Fee Calculation via active PromotionSetting.
    """
    promo = PromotionSetting.get_settings()
    return promo.calculate_delivery_fee(total_items=total_items, weight_grams=weight_grams, zone=zone)


class Coupon(models.Model):
    DISCOUNT_TYPE_CHOICES = [
        ('FIXED', 'Fixed Amount (৳)'),
        ('PERCENT', 'Percentage (%)'),
    ]

    code = models.CharField(max_length=50, unique=True, help_text="Coupon code in uppercase (e.g. CRUNCH50)")
    discount_type = models.CharField(max_length=10, choices=DISCOUNT_TYPE_CHOICES, default='FIXED')
    discount_value = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('50.00'), help_text="Discount value in ৳ or %")
    min_jars = models.PositiveIntegerField(default=1, help_text="Minimum jars required to use this coupon.")
    min_subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), help_text="Minimum cart subtotal in ৳ required.")
    is_active = models.BooleanField(default=True, help_text="Whether this coupon is active.")
    usage_limit = models.PositiveIntegerField(null=True, blank=True, help_text="Max uses. Leave empty for unlimited.")
    used_count = models.PositiveIntegerField(default=0, help_text="Times this coupon has been redeemed.")
    one_use_per_customer = models.BooleanField(default=False, help_text="Each customer phone number can only use this coupon once.")
    previous_customers_only = models.BooleanField(default=False, help_text="Only phone numbers with at least one previous DELIVERED order can use this coupon.")
    valid_from = models.DateTimeField(null=True, blank=True, help_text="Start date.")
    valid_to = models.DateTimeField(null=True, blank=True, help_text="Expiry date.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Coupon"
        verbose_name_plural = "Coupons"
        ordering = ['-created_at']

    def __str__(self):
        val = f"৳{int(self.discount_value)}" if self.discount_type == 'FIXED' else f"{int(self.discount_value)}%"
        return f"{self.code} ({val} OFF)"

    def save(self, *args, **kwargs):
        if self.code:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def is_valid_now(self):
        if not self.is_active:
            return False, "This coupon is currently inactive."
        if self.usage_limit is not None and self.used_count >= self.usage_limit:
            return False, "This coupon limit has been reached."
        from django.utils import timezone
        now = timezone.now()
        if self.valid_from and now < self.valid_from:
            return False, "This coupon is not yet active."
        if self.valid_to and now > self.valid_to:
            return False, "This coupon has expired."
        return True, ""

    @staticmethod
    def _normalize_phone_last10(phone_number: str) -> str:
        digits = ''.join(c for c in str(phone_number or '') if c.isdigit())
        return digits[-10:] if len(digits) >= 10 else digits

    def validate_for_customer(self, phone_number: str):
        """
        Validate per-customer coupon eligibility based on phone number:
        1. If `previous_customers_only` is True, requires >= 1 prior DELIVERED order with this phone.
        2. If `one_use_per_customer` is True, blocks if this phone already used this coupon on any non-cancelled order.
        """
        if not self.previous_customers_only and not self.one_use_per_customer:
            return True, ""

        last10 = self._normalize_phone_last10(phone_number)
        if not last10 or len(last10) < 8:
            if self.previous_customers_only:
                return False, "Please enter your phone number first."
            return False, "Please enter a valid phone number."

        if self.previous_customers_only:
            has_delivered = Order.objects.filter(
                is_deleted=False,
                order_status='DELIVERED',
                customer_phone__icontains=last10,
            ).exists()
            if not has_delivered:
                return False, "This coupon is for previous customers only."

        if self.one_use_per_customer or self.previous_customers_only:
            already_used = Order.objects.filter(
                is_deleted=False,
                coupon_code__iexact=self.code,
                customer_phone__icontains=last10,
            ).exclude(order_status='CANCELLED').exists()
            if already_used:
                return False, "You have already used this coupon."

        return True, ""

    def calculate_discount(self, subtotal, total_items: int):
        valid, msg = self.is_valid_now()
        if not valid:
            return Decimal('0.00'), msg
        subtotal_dec = Decimal(str(subtotal or '0.00'))
        min_sub_dec = Decimal(str(self.min_subtotal or '0.00'))
        discount_val = Decimal(str(self.discount_value or '0.00'))

        if total_items < self.min_jars:
            return Decimal('0.00'), f"This coupon requires at least {self.min_jars} jar{'s' if self.min_jars > 1 else ''} in your cart."
        if subtotal_dec < min_sub_dec:
            return Decimal('0.00'), f"This coupon requires a minimum cart subtotal of ৳{min_sub_dec:.0f}."

        if self.discount_type == 'PERCENT':
            discount = (subtotal_dec * discount_val) / Decimal('100.00')
        else:
            discount = discount_val

        discount = min(subtotal_dec, discount)
        return Decimal(str(discount)).quantize(Decimal('0.01')), ""


class Order(models.Model):
    ZONE_CHOICES = [
        ('INSIDE_DHAKA', 'Inside Dhaka City'),
        ('OUTSIDE_DHAKA', 'Outside Dhaka (Nationwide)'),
    ]

    PAYMENT_METHOD_CHOICES = [
        ('BKASH_ONLINE', 'bKash Direct Online Payment'),
        ('COD', 'Cash on Delivery (COD)'),
        ('BKASH', 'bKash (Send Money / Manual)'),
        ('NAGAD', 'Nagad (Send Money / Manual)'),
    ]

    PAYMENT_STATUS_CHOICES = [
        ('UNPAID', 'Unpaid (COD)'),
        ('PENDING_PAYMENT', 'Pending bKash Online Payment'),
        ('PENDING_VERIFICATION', 'Pending Manual Verification'),
        ('PAID', 'Payment Received & Verified'),
        ('REFUNDED', 'Refunded'),
        ('FAILED', 'Payment Failed'),
    ]

    ORDER_STATUS_CHOICES = [
        ('PENDING', 'Pending Confirmation'),
        ('CONFIRMED', 'Order Confirmed & In Queue'),
        ('PACKING', 'Packing Fresh Jars'),
        ('OUT_FOR_DELIVERY', 'Out for Delivery / Shipped via Courier'),
        ('DELIVERED', 'Delivered 🎉'),
        ('CANCELLED', 'Cancelled / Returned'),
    ]

    CANCEL_REASON_CHOICES = [
        ('NO_RESPONSE', 'ফোন রিসিভ করেনি (No Response on Call)'),
        ('CUSTOMER_CANCELLED', 'কাস্টমার নিজেই বাতিল করেছেন (Customer Changed Mind)'),
        ('WRONG_NUMBER', 'ভুল বা বন্ধ নম্বর (Wrong / Switched-Off Number)'),
        ('DUPLICATE_ORDER', 'ডুপ্লিকেট অর্ডার (Duplicate Order)'),
        ('HIGH_DELIVERY_FEE', 'ডেলিভারি চার্জ সমস্যা (Delivery Charge Issue)'),
        ('OUT_OF_STOCK', 'স্টক শেষ (Out of Stock)'),
        ('FAKE_SPAM', 'ফেক / স্প্যাম অর্ডার (Fake / Spam Order)'),
        ('COURIER_RETURN', 'কুরিয়ার রিটার্ন / ডেলিভারি ব্যর্থ (Courier Return / Failed)'),
        ('OTHER', 'অন্যান্য কারণ (Other Reason)'),
    ]

    order_number = models.CharField(max_length=32, unique=True, editable=False)
    
    # Customer Details
    customer_name = models.CharField(max_length=150)
    customer_phone = models.CharField(max_length=20, db_index=True)
    customer_email = models.EmailField(blank=True, null=True)
    
    # Address
    delivery_address = models.TextField(help_text="House, Road, Area, Landmark")
    delivery_city = models.CharField(max_length=100, default="Dhaka")
    delivery_zone = models.CharField(max_length=30, choices=ZONE_CHOICES, default='INSIDE_DHAKA', db_index=True)
    
    # Financials in BDT
    delivery_fee = models.DecimalField(max_digits=8, decimal_places=2, default=150.00)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    coupon_code = models.CharField(max_length=50, blank=True, null=True, help_text="Coupon code applied to this order")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    
    # Courier Integration (Pathao & Steadfast)
    COURIER_CHOICES = [
        ('PATHAO', 'Pathao Courier'),
        ('STEADFAST', 'Steadfast Courier'),
    ]
    courier_provider = models.CharField(max_length=30, choices=COURIER_CHOICES, default='PATHAO', blank=True, null=True)

    # Pathao Courier Tracking & Consignment
    pathao_consignment_id = models.CharField(max_length=100, blank=True, null=True, help_text="Pathao Consignment ID")
    pathao_tracking_code = models.CharField(max_length=100, blank=True, null=True, help_text="Pathao Public Tracking Code")
    pathao_order_status = models.CharField(max_length=50, blank=True, null=True, help_text="Status synced from Pathao Courier")

    # Steadfast Courier Tracking & Consignment
    steadfast_consignment_id = models.CharField(max_length=100, blank=True, null=True, help_text="Steadfast Consignment ID")
    steadfast_tracking_code = models.CharField(max_length=100, blank=True, null=True, help_text="Steadfast Public Tracking Code")
    steadfast_order_status = models.CharField(max_length=50, blank=True, null=True, help_text="Status synced from Steadfast Courier")
    
    # Payment Info
    payment_method = models.CharField(max_length=30, choices=PAYMENT_METHOD_CHOICES, default='BKASH_ONLINE', db_index=True)
    payment_status = models.CharField(max_length=30, choices=PAYMENT_STATUS_CHOICES, default='UNPAID', db_index=True)
    payment_sender_number = models.CharField(max_length=20, blank=True, help_text="Customer bKash/Nagad number")
    payment_trx_id = models.CharField(max_length=100, blank=True, help_text="bKash / Nagad Transaction ID")
    bkash_payment_id = models.CharField(max_length=100, blank=True, null=True, help_text="Official bKash PGW Payment ID")
    
    # Marketing & Ad Attribution Tracking
    utm_source = models.CharField(max_length=100, blank=True, default='', db_index=True, help_text="e.g. facebook, instagram, google, tiktok")
    utm_medium = models.CharField(max_length=100, blank=True, default='', help_text="e.g. cpc, paid, social, bio")
    utm_campaign = models.CharField(max_length=255, blank=True, default='', db_index=True, help_text="Campaign name e.g. Winter_Pickle_Sale_2026")
    utm_content = models.CharField(max_length=255, blank=True, default='', help_text="Ad creative name e.g. Spicy_Garlic_Video_Ad")
    utm_term = models.CharField(max_length=255, blank=True, default='', help_text="Keyword or target audience")
    meta_ad_id = models.CharField(max_length=100, blank=True, default='', db_index=True, help_text="Meta Ad ID from URL parameter (e.g. {{ad.id}})")
    meta_adset_id = models.CharField(max_length=100, blank=True, default='', help_text="Meta AdSet ID from URL parameter")
    meta_campaign_id = models.CharField(max_length=100, blank=True, default='', help_text="Meta Campaign ID from URL parameter")
    meta_fbclid = models.CharField(max_length=255, blank=True, default='', help_text="Facebook Click Identifier (fbclid)")
    traffic_source = models.CharField(max_length=150, blank=True, default='', help_text="Resolved traffic source summary (e.g. Meta Ads, Google Ads, Organic)")
    landing_url = models.TextField(blank=True, default='', help_text="First landing page URL with parameters")
    referrer_url = models.TextField(blank=True, default='', help_text="External HTTP Referer on entry")

    # Order Status & Management
    order_status = models.CharField(max_length=30, choices=ORDER_STATUS_CHOICES, default='PENDING', db_index=True)
    is_notification_seen = models.BooleanField(default=False, db_index=True, help_text="True once staff has seen this new order notification")
    cancel_reason = models.CharField(max_length=50, choices=CANCEL_REASON_CHOICES, blank=True, default='', help_text="Reason why the order/parcel was cancelled")
    cancel_reason_note = models.TextField(blank=True, default='', help_text="Additional details about cancellation")
    customer_notes = models.TextField(blank=True, help_text="Customer special request")
    admin_notes = models.TextField(blank=True, help_text="Internal notes / rider info")
    
    # Soft Delete / Safety Fields
    is_deleted = models.BooleanField(default=False, db_index=True, help_text="Soft deleted / moved to trash")
    deleted_at = models.DateTimeField(null=True, blank=True, help_text="Timestamp when moved to trash")
    
    # Status Timestamps for Precise Financial & Analytics Reporting
    confirmed_at = models.DateTimeField(null=True, blank=True, db_index=True, help_text="Timestamp when order was confirmed")
    delivered_at = models.DateTimeField(null=True, blank=True, db_index=True, help_text="Timestamp when parcel was delivered to customer")

    # Feedback Review Reminder Tracking
    feedback_request_sent_at = models.DateTimeField(null=True, blank=True, db_index=True, help_text="Timestamp when WhatsApp review request was sent")
    feedback_request_count = models.PositiveIntegerField(default=0, help_text="Total review request reminders sent")

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Managers
    objects = ActiveOrderManager()
    all_objects = AllOrderManager()
    trash_objects = TrashOrderManager()

    class Meta:
        ordering = ['-created_at']
        base_manager_name = 'all_objects'
        indexes = [
            models.Index(fields=['-created_at']),
            models.Index(fields=['order_status', '-created_at']),
            models.Index(fields=['customer_phone']),
            models.Index(fields=['is_deleted', 'order_status']),
            models.Index(fields=['payment_status']),
            models.Index(fields=['delivery_zone']),
            models.Index(fields=['delivered_at']),
            models.Index(fields=['confirmed_at']),
        ]


    @property
    def get_full_cancel_reason(self):
        """Human-readable cancellation reason combining choice label and optional note."""
        label = self.get_cancel_reason_display() if self.cancel_reason else ''
        note = (self.cancel_reason_note or '').strip()
        if label and note:
            return f"{label} — {note}"
        return label or note

    def soft_delete(self):
        from django.utils import timezone
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=['is_deleted', 'deleted_at'])

    def restore(self):
        self.is_deleted = False
        self.deleted_at = None
        self.save(update_fields=['is_deleted', 'deleted_at'])

    def save(self, *args, **kwargs):
        from django.utils import timezone
        now = timezone.now()

        # Auto-record confirmed_at when order moves to confirmed or later stages
        if self.order_status in ['CONFIRMED', 'PACKING', 'OUT_FOR_DELIVERY', 'DELIVERED']:
            if not self.confirmed_at:
                self.confirmed_at = now
        elif self.order_status in ['PENDING', 'CANCELLED'] and not self.id:
            self.confirmed_at = None

        # Auto-record delivered_at when order status reaches DELIVERED
        if self.order_status == 'DELIVERED':
            if not self.delivered_at:
                self.delivered_at = now
            if self.payment_status == 'UNPAID':
                self.payment_status = 'PAID'
        elif self.order_status in ['PENDING', 'CANCELLED'] and self.delivered_at:
            self.delivered_at = None

        if not self.order_number:
            import re
            # Sequential periodical order numbering starting from PKP-00001 (e.g. PKP-00001, PKP-00002, ...)
            existing_pks = Order.all_objects.values_list('order_number', flat=True)
            max_num = 0
            for onum in existing_pks:
                match = re.search(r'^(?:PKP-|order-|ORD-)?0*(\d{1,5})$', str(onum).strip(), re.IGNORECASE)
                if match:
                    try:
                        val = int(match.group(1))
                        if val < 100000:
                            max_num = max(max_num, val)
                    except ValueError:
                        pass
            
            candidate = max_num + 1
            cand_str = f"PKP-{candidate:05d}"
            while Order.all_objects.filter(order_number=cand_str).exists():
                candidate += 1
                cand_str = f"PKP-{candidate:05d}"
            self.order_number = cand_str

        # Auto-detect delivery zone and city from delivery address on new orders only;
        # never overwrite explicit admin edits on existing orders.
        if self.delivery_address:
            if not self.pk:
                auto_zone, auto_city = detect_dhaka_and_city(self.delivery_address)
                if not self.delivery_zone or (self.delivery_zone == 'INSIDE_DHAKA' and auto_zone == 'OUTSIDE_DHAKA'):
                    self.delivery_zone = auto_zone
                if not self.delivery_city or self.delivery_city in ('Dhaka', 'Outside Dhaka'):
                    self.delivery_city = auto_city
            elif not self.delivery_zone or not self.delivery_city:
                auto_zone, auto_city = detect_dhaka_and_city(self.delivery_address)
                if not self.delivery_zone:
                    self.delivery_zone = auto_zone
                if not self.delivery_city:
                    self.delivery_city = auto_city

        # Synchronize customer instruction and delivery instruction
        clean_cust_notes = (self.customer_notes or '').strip()
        clean_admin_notes = (self.admin_notes or '').strip()
        if clean_cust_notes and not clean_admin_notes:
            self.admin_notes = clean_cust_notes
        elif clean_admin_notes and not clean_cust_notes:
            self.customer_notes = clean_admin_notes
        elif not clean_cust_notes and not clean_admin_notes:
            self.customer_notes = ''
            self.admin_notes = ''
        elif clean_cust_notes:
            self.customer_notes = clean_cust_notes
            self.admin_notes = clean_cust_notes

        super().save(*args, **kwargs)

    @property
    def delivery_instruction(self):
        """
        Unified Customer and Delivery Instruction.
        """
        return (self.customer_notes or self.admin_notes or '').strip()

    @property
    def is_from_ad(self):
        """True if order originated from a paid ad or tracked social click."""
        if any([self.meta_fbclid, self.meta_ad_id, self.meta_campaign_id, self.utm_campaign, self.utm_content]):
            return True
        if self.utm_medium and self.utm_medium.lower() in ('cpc', 'paid', 'ads', 'paid_social', 'ppc', 'cpa'):
            return True
        if self.traffic_source and 'ad' in self.traffic_source.lower():
            return True
        # Check fallback meta_order_tracking.json for older orders
        try:
            from store.meta_capi import get_order_tracking_keys
            tk = get_order_tracking_keys(self.order_number)
            if tk and (tk.get('fbc') or tk.get('utm_campaign') or tk.get('ad_id')):
                return True
        except Exception:
            pass
        return False

    @property
    def ad_attribution_summary(self):
        """
        Returns structured ad attribution details for Dashboard badges & cards.
        Automatically falls back to meta_order_tracking.json for historical orders.
        """
        if hasattr(self, '_cached_ad_attr'):
            return self._cached_ad_attr

        src = (self.utm_source or '').strip()
        med = (self.utm_medium or '').strip()
        camp = (self.utm_campaign or '').strip()
        cont = (self.utm_content or '').strip()
        term = (self.utm_term or '').strip()
        ad_id = (self.meta_ad_id or '').strip()
        adset_id = (self.meta_adset_id or '').strip()
        camp_id = (self.meta_campaign_id or '').strip()
        fbclid = (self.meta_fbclid or '').strip()
        t_source = (self.traffic_source or '').strip()
        ref = (self.referrer_url or '').strip()
        land = (self.landing_url or '').strip()
        ua_browser = ''

        # Fallback to JSON tracking file for historical orders or extra UA info
        try:
            from store.meta_capi import get_order_tracking_keys
            tk = get_order_tracking_keys(self.order_number) or {}
            fbc = (tk.get('fbc') or '').strip()
            if not fbclid and fbc.startswith('fb.') and fbc.count('.') >= 3:
                fbclid = fbc.split('.', 3)[3]
            elif not fbclid and fbc:
                fbclid = fbc
            if not src:
                src = (tk.get('utm_source') or '').strip()
            if not med:
                med = (tk.get('utm_medium') or '').strip()
            if not camp:
                camp = (tk.get('utm_campaign') or '').strip()
            if not cont:
                cont = (tk.get('utm_content') or '').strip()
            if not ad_id:
                ad_id = (tk.get('ad_id') or '').strip()
            if not adset_id:
                adset_id = (tk.get('adset_id') or '').strip()
            if not camp_id:
                camp_id = (tk.get('campaign_id') or '').strip()
            ua = (tk.get('client_user_agent') or '').strip()
            if any(x in ua for x in ('FBAN', 'FBAV', 'FB_IAB', 'FBIOS')):
                ua_browser = 'Facebook App'
            elif 'Instagram' in ua:
                ua_browser = 'Instagram App'
            elif 'WhatsApp' in ua:
                ua_browser = 'WhatsApp'
        except Exception:
            pass

        src_low = src.lower()
        ref_low = ref.lower()
        is_paid = bool(
            fbclid or ad_id or camp_id or camp or cont
            or med.lower() in ('cpc', 'paid', 'ads', 'paid_social', 'ppc', 'cpa')
        )

        # Determine Platform & Badge Styling
        if is_paid and ('ig' in src_low or 'instagram' in src_low or ua_browser == 'Instagram App'):
            platform = 'Instagram Ad'
            short_badge = f"IG Ad: {cont or camp}" if (cont or camp) else "Instagram Ad"
            icon = 'fa-brands fa-instagram'
            badge_class = 'bg-pink-50 text-pink-800 border-pink-200'
        elif is_paid and ('google' in src_low or 'gclid' in land.lower()):
            platform = 'Google Ad'
            short_badge = f"Google Ad: {camp}" if camp else "Google Ad"
            icon = 'fa-brands fa-google'
            badge_class = 'bg-amber-50 text-amber-900 border-amber-200'
        elif is_paid and ('tiktok' in src_low or 'ttclid' in land.lower()):
            platform = 'TikTok Ad'
            short_badge = f"TikTok Ad: {cont or camp}" if (cont or camp) else "TikTok Ad"
            icon = 'fa-brands fa-tiktok'
            badge_class = 'bg-slate-900 text-white border-slate-800'
        elif is_paid or fbclid:
            platform = 'Facebook / Meta Ad'
            label_detail = cont or camp or (f"Ad #{ad_id[-6:]}" if ad_id else "")
            short_badge = f"Meta Ad: {label_detail}" if label_detail else "Meta Ad"
            icon = 'fa-brands fa-facebook'
            badge_class = 'bg-blue-50 text-blue-800 border-blue-200'
        elif ua_browser == 'Facebook App' or 'facebook.com' in ref_low or 'fb.com' in ref_low or src_low in ('fb', 'facebook'):
            platform = 'Facebook (App / Organic)'
            short_badge = 'Facebook'
            icon = 'fa-brands fa-facebook-f'
            badge_class = 'bg-indigo-50 text-indigo-800 border-indigo-200'
        elif ua_browser == 'Instagram App' or 'instagram.com' in ref_low or src_low in ('ig', 'instagram'):
            platform = 'Instagram (App / Bio)'
            short_badge = 'Instagram'
            icon = 'fa-brands fa-instagram'
            badge_class = 'bg-pink-50 text-pink-700 border-pink-200'
        elif ua_browser == 'WhatsApp' or 'wa.me' in ref_low or 'whatsapp' in src_low:
            platform = 'WhatsApp'
            short_badge = 'WhatsApp'
            icon = 'fa-brands fa-whatsapp'
            badge_class = 'bg-emerald-50 text-emerald-800 border-emerald-200'
        elif 'google.' in ref_low or src_low == 'google':
            platform = 'Google Search'
            short_badge = 'Google Organic'
            icon = 'fa-brands fa-google'
            badge_class = 'bg-emerald-50 text-emerald-800 border-emerald-200'
        else:
            platform = t_source or 'Direct / Website'
            short_badge = 'Direct'
            icon = 'fa-solid fa-globe'
            badge_class = 'bg-gray-100 text-gray-600 border-gray-200'

        if len(short_badge) > 32:
            short_badge = short_badge[:30] + '…'

        res = {
            'is_ad': is_paid,
            'platform': platform,
            'short_badge': short_badge,
            'icon': icon,
            'badge_class': badge_class,
            'ad_name': cont,
            'campaign_name': camp,
            'adset_name': term,
            'ad_id': ad_id,
            'adset_id': adset_id,
            'campaign_id': camp_id,
            'utm_source': src,
            'utm_medium': med,
            'fbclid': fbclid,
            'browser_app': ua_browser,
            'referrer_url': ref,
            'landing_url': land,
        }
        self._cached_ad_attr = res
        return res


    @property
    def total_items_count(self):
        return sum(item.quantity for item in self.items.all())

    @property
    def total_weight_grams(self):
        return sum(item.jar_weight_grams * item.quantity for item in self.items.all())

    @property
    def total_weight_kg(self):
        return round(self.total_weight_grams / 1000.0, 2)

    @property
    def billing_weight_kg(self):
        return max(1, math.ceil(self.total_weight_grams / 1000.0))

    @property
    def badge_color(self):
        colors = {
            'PENDING': 'bg-amber-50 text-amber-900 border-amber-300 ring-1 ring-amber-400/20',
            'CONFIRMED': 'bg-blue-50 text-blue-900 border-blue-300 ring-1 ring-blue-400/20',
            'PACKING': 'bg-purple-50 text-purple-900 border-purple-300 ring-1 ring-purple-400/20',
            'OUT_FOR_DELIVERY': 'bg-indigo-50 text-indigo-900 border-indigo-300 ring-1 ring-indigo-400/20',
            'DELIVERED': 'bg-emerald-50 text-emerald-900 border-emerald-300 ring-1 ring-emerald-400/20',
            'CANCELLED': 'bg-rose-50 text-rose-900 border-rose-300 ring-1 ring-rose-400/20',
        }
        return colors.get(self.order_status, 'bg-gray-100 text-gray-800 border-gray-300')

    @property
    def status_icon(self):
        """
        Returns FontAwesome icon class with matching color for the order status.
        """
        icons = {
            'PENDING': 'fa-solid fa-clock text-amber-600',
            'CONFIRMED': 'fa-solid fa-circle-check text-blue-600',
            'PACKING': 'fa-solid fa-box-open text-purple-600',
            'OUT_FOR_DELIVERY': 'fa-solid fa-truck-fast text-indigo-600',
            'DELIVERED': 'fa-solid fa-circle-check text-emerald-600',
            'CANCELLED': 'fa-solid fa-circle-xmark text-rose-600',
        }
        return icons.get(self.order_status, 'fa-solid fa-circle-question text-gray-500')

    @property
    def status_icon_pure(self):
        """
        Returns bare FontAwesome icon class without color classes.
        """
        icons = {
            'PENDING': 'fa-solid fa-clock',
            'CONFIRMED': 'fa-solid fa-circle-check',
            'PACKING': 'fa-solid fa-box-open',
            'OUT_FOR_DELIVERY': 'fa-solid fa-truck-fast',
            'DELIVERED': 'fa-solid fa-circle-check',
            'CANCELLED': 'fa-solid fa-circle-xmark',
        }
        return icons.get(self.order_status, 'fa-solid fa-circle-question')

    @property
    def status_dot_class(self):
        dots = {
            'PENDING': 'bg-amber-500',
            'CONFIRMED': 'bg-blue-500',
            'PACKING': 'bg-purple-500',
            'OUT_FOR_DELIVERY': 'bg-indigo-500',
            'DELIVERED': 'bg-emerald-500',
            'CANCELLED': 'bg-rose-500',
        }
        return dots.get(self.order_status, 'bg-gray-400')

    @property
    def status_emoji(self):
        emojis = {
            'PENDING': '🟡',
            'CONFIRMED': '🔵',
            'PACKING': '📦',
            'OUT_FOR_DELIVERY': '🚚',
            'DELIVERED': '🟢',
            'CANCELLED': '🔴',
        }
        return emojis.get(self.order_status, '⚪')

    @property
    def status_select_class(self):
        """
        Distinct vibrant background, text, and border styling for the dropdown selector itself based on status.
        """
        classes = {
            'PENDING': 'bg-amber-100 text-amber-950 border-amber-400 hover:bg-amber-200/90 focus:ring-amber-400',
            'CONFIRMED': 'bg-blue-100 text-blue-950 border-blue-400 hover:bg-blue-200/90 focus:ring-blue-400',
            'PACKING': 'bg-purple-100 text-purple-950 border-purple-400 hover:bg-purple-200/90 focus:ring-purple-400',
            'OUT_FOR_DELIVERY': 'bg-indigo-100 text-indigo-950 border-indigo-400 hover:bg-indigo-200/90 focus:ring-indigo-400',
            'DELIVERED': 'bg-emerald-100 text-emerald-950 border-emerald-400 hover:bg-emerald-200/90 focus:ring-emerald-400',
            'CANCELLED': 'bg-rose-100 text-rose-950 border-rose-400 hover:bg-rose-200/90 focus:ring-rose-400',
        }
        return classes.get(self.order_status, 'bg-gray-100 text-gray-900 border-gray-300')



    @property
    def customer_score(self):
        """
        Calculates customer delivery trust & fraud risk score based on recipient phone order history.
        """
        if hasattr(self, '_cached_customer_score'):
            return self._cached_customer_score
        res = self._compute_customer_score()
        self._cached_customer_score = res
        return res

    def _compute_customer_score(self):
        from django.db.models import Sum
        clean_digits = ''.join(c for c in (self.customer_phone or '') if c.isdigit())
        last_10 = clean_digits[-10:] if len(clean_digits) >= 10 else clean_digits

        # 0. Check if customer is manually blacklisted / blocked in the system
        if last_10:
            try:
                from dashboard.models import BlacklistedCustomer
                if BlacklistedCustomer.is_phone_blocked(last_10):
                    return {
                        'score': 0,
                        'rate': '0%',
                        'stars': '0.0',
                        'total_orders': 1,
                        'delivered_count': 0,
                        'cancelled_count': 1,
                        'returned_count': 1,
                        'in_transit_count': 0,
                        'total_spent': 0,
                        'courier_fault_count': 0,
                        'badge_class': 'bg-rose-600 text-white border-rose-700 shadow-xs font-black',
                        'icon': 'fa-solid fa-ban text-white',
                        'label': '🚫 Blacklisted Spammer',
                        'short_label': '🚫 Blocked',
                        'risk_level': 'BLACKLISTED',
                        'risk_title': '🚫 Blacklisted Spammer (অর্ডার নিষিদ্ধ)',
                        'text': 'This phone number is actively blacklisted / blocked in store settings'
                    }
            except Exception:
                pass

        if not last_10:
            return {
                'score': 100,
                'rate': '100%',
                'stars': '5.0',
                'total_orders': 1,
                'delivered_count': 0,
                'cancelled_count': 0,
                'returned_count': 0,
                'in_transit_count': 1,
                'total_spent': 0,
                'courier_fault_count': 0,
                'badge_class': 'bg-emerald-100 text-emerald-800 border-emerald-300',
                'icon': 'fa-solid fa-circle-check text-emerald-600',
                'label': '🟢 Good Client',
                'short_label': '🟢 Verified',
                'risk_level': 'SAFE',
                'risk_title': 'Good / Verified',
                'text': 'Verified Recipient Phone'
            }
        
        all_orders = Order.all_objects.filter(customer_phone__icontains=last_10)
        
        # Check returns and identify courier/merchant faults vs customer rejections
        non_customer_fault_reasons = {'COURIER_DELAY', 'DAMAGED_IN_TRANSIT', 'COURIER_FAULT', 'WRONG_ITEM'}
        courier_fault_order_ids = set()
        customer_returns_count = 0
        try:
            from dashboard.models import OrderReturn
            returns_qs = OrderReturn.objects.filter(order__in=all_orders)
            courier_fault_order_ids = set(
                returns_qs.filter(return_reason__in=non_customer_fault_reasons).values_list('order_id', flat=True)
            )
            customer_returns_count = returns_qs.exclude(return_reason__in=non_customer_fault_reasons).count()
        except Exception:
            pass

        # Also identify orders where notes explicitly state courier issues
        courier_keywords = ['courier delay', 'damaged in transit', 'courier fault', 'courier rto', 'lost by courier', 'courier return']
        for o in all_orders.filter(order_status='CANCELLED'):
            note = (o.admin_notes or '').lower()
            if getattr(o, 'cancel_reason', '') == 'COURIER_RETURN' or any(kw in note for kw in courier_keywords):
                courier_fault_order_ids.add(o.id)

        courier_fault_count = len(courier_fault_order_ids)

        # Countable orders for customer: EXCLUDE courier-fault cancelled/returned orders completely!
        # Only customer's valid orders and customer-initiated cancellations/returns are counted.
        countable_orders = all_orders.exclude(id__in=courier_fault_order_ids)
        total = countable_orders.count()
        if total == 0:
            total = 1  # Base minimum for the active customer interaction

        delivered = countable_orders.filter(order_status='DELIVERED').count()
        in_transit = countable_orders.filter(order_status__in=['CONFIRMED', 'PACKING', 'OUT_FOR_DELIVERY']).count()
        customer_cancelled = countable_orders.filter(order_status='CANCELLED').count()
        total_cancelled_all = all_orders.filter(order_status='CANCELLED').count()
        
        # Effective rejections attributable to customer
        effective_customer_rejections = max(customer_returns_count, customer_cancelled)
        
        delivered_orders_sum = countable_orders.filter(order_status='DELIVERED').aggregate(total_spent=Sum('total_amount'))['total_spent'] or 0

        common_stats = {
            'total_orders': total,
            'delivered_count': delivered,
            'cancelled_count': customer_cancelled,
            'total_cancelled_all': total_cancelled_all,
            'returned_count': effective_customer_rejections,
            'courier_fault_count': courier_fault_count,
            'in_transit_count': in_transit,
            'total_spent': delivered_orders_sum,
        }
        
        if total <= 1:
            courier_note = f" • Prior {courier_fault_count} courier issue(s) excluded" if courier_fault_count > 0 else ""
            if effective_customer_rejections == 0:
                return {
                    **common_stats,
                    'score': 100,
                    'rate': '100%',
                    'stars': '5.0',
                    'badge_class': 'bg-blue-50 text-blue-800 border-blue-200',
                    'icon': 'fa-solid fa-user-check text-blue-600',
                    'label': 'New Client (1st Order)',
                    'short_label': '🔵 New (1st)',
                    'risk_level': 'NEW',
                    'risk_title': 'New Customer (1st Order)',
                    'text': f'1st Order on Pickpickles • Verify Address{courier_note}'
                }
            else:
                return {
                    **common_stats,
                    'score': 0,
                    'rate': '0%',
                    'stars': '1.0',
                    'badge_class': 'bg-rose-50 text-rose-800 border-rose-200',
                    'icon': 'fa-solid fa-triangle-exclamation text-rose-600',
                    'label': 'Refused Order',
                    'short_label': '🔴 Refused',
                    'risk_level': 'RISKY',
                    'risk_title': 'Customer Refused Delivery',
                    'text': 'Customer deliberately refused delivery'
                }
        
        # Calculate success rate based on countable orders
        success_rate = round((delivered / total) * 100) if total > 0 else 100
        if success_rate > 100:
            success_rate = 100

        if effective_customer_rejections == 0:
            courier_note = f" (Excluded {courier_fault_count} Courier RTO)" if courier_fault_count > 0 else ""
            return {
                **common_stats,
                'score': 100,
                'rate': '100%',
                'stars': '5.0',
                'badge_class': 'bg-emerald-50 text-emerald-800 border-emerald-200',
                'icon': 'fa-solid fa-shield-check text-emerald-600',
                'label': f'Safe Client ({total} Orders)',
                'short_label': f'🟢 Safe ({total} Orders)',
                'risk_level': 'GOOD',
                'risk_title': f'100% Safe Customer ({total} Orders • 0 Customer Refusals){courier_note}',
                'text': f'{total} Orders • 0 Customer Rejections{courier_note}'
            }
        elif success_rate >= 70:
            return {
                **common_stats,
                'score': success_rate,
                'rate': f'{success_rate}%',
                'stars': f'{round(success_rate / 20.0, 1)}',
                'badge_class': 'bg-amber-50 text-amber-900 border-amber-200',
                'icon': 'fa-solid fa-circle-exclamation text-amber-600',
                'label': f'Moderate Risk ({success_rate}%)',
                'short_label': f'🟡 {success_rate}% ({total} Orders)',
                'risk_level': 'MODERATE',
                'risk_title': f'Moderate Risk ({effective_customer_rejections} Customer Cancellations)',
                'text': f'{delivered} Delivered / {total} Total Orders'
            }
        else:
            return {
                **common_stats,
                'score': success_rate,
                'rate': f'{success_rate}%',
                'stars': f'{round(success_rate / 20.0, 1)}',
                'badge_class': 'bg-rose-50 text-rose-800 border-rose-200',
                'icon': 'fa-solid fa-triangle-exclamation text-rose-600',
                'label': f'Risky Client ({success_rate}%)',
                'short_label': f'🔴 Risky ({success_rate}%)',
                'risk_level': 'RISKY',
                'risk_title': f'High Return Risk ({effective_customer_rejections} Customer Refusals)',
                'text': f'{effective_customer_rejections} Customer Rejections / {total} Orders'
            }

    @property
    def active_courier(self):
        """Returns the courier used for this order: 'STEADFAST', 'PATHAO', or None."""
        if self.steadfast_consignment_id or self.courier_provider == 'STEADFAST':
            return 'STEADFAST'
        if self.pathao_consignment_id or self.courier_provider == 'PATHAO':
            return 'PATHAO'
        return None

    @property
    def active_courier_name(self):
        if self.active_courier == 'STEADFAST':
            return 'Steadfast Courier'
        if self.active_courier == 'PATHAO':
            return 'Pathao Courier'
        return 'Not Dispatched'

    @property
    def active_consignment_id(self):
        if self.active_courier == 'STEADFAST':
            return self.steadfast_consignment_id
        return self.pathao_consignment_id

    @property
    def active_tracking_code(self):
        if self.active_courier == 'STEADFAST':
            return self.steadfast_tracking_code or self.steadfast_consignment_id
        return self.pathao_tracking_code or self.pathao_consignment_id

    @property
    def active_courier_status(self):
        if self.active_courier == 'STEADFAST':
            return self.steadfast_order_status
        return self.pathao_order_status

    @property
    def is_courier_delivered(self):
        c = (self.active_courier_status or '').lower()
        return any(term in c for term in ['delivered', 'partial_delivered', 'partial_delivery'])

    @property
    def is_courier_in_transit(self):
        c = (self.active_courier_status or '').lower()
        return any(term in c for term in ['transit', 'delivery', 'sent_to_hub']) or self.is_courier_delivered

    @property
    def is_courier_picked_up(self):
        c = (self.active_courier_status or '').lower()
        return any(term in c for term in ['picked_up', 'received_at_hub']) or self.is_courier_in_transit

    @property
    def active_courier_status_display(self):
        if not self.active_courier_status:
            return "In Review" if (self.steadfast_consignment_id or self.pathao_consignment_id) else "Not Dispatched"
        raw = str(self.active_courier_status).strip().lower().replace('-', '_').replace(' ', '_')
        display_map = {
            'in_review': 'In Review',
            'pending': 'Pending Pickup',
            'created': 'Booking Created',
            'pickup_requested': 'Pickup Requested',
            'picked_up': 'Picked Up',
            'received_at_hub': 'Received at Hub',
            'in_transit': 'In Transit',
            'out_for_delivery': 'Out for Delivery',
            'hold': 'On Hold',
            'delivered': 'Delivered',
            'delivered_approval_pending': 'Delivered',
            'partial_delivered': 'Partially Delivered',
            'partial_delivery': 'Partially Delivered',
            'cancelled': 'Cancelled',
            'cancelled_approval_pending': 'Cancelled',
            'returned': 'Returned',
        }
        return display_map.get(raw, self.active_courier_status.replace('_', ' ').title())

    @property
    def active_courier_status_badge_class(self):
        c = (self.active_courier_status or '').lower()
        if 'delivered' in c:
            return 'bg-emerald-50 text-emerald-800 border-emerald-300 ring-1 ring-emerald-500/20'
        if 'transit' in c or 'delivery' in c:
            return 'bg-blue-50 text-blue-800 border-blue-300 ring-1 ring-blue-500/20'
        if 'cancel' in c or 'return' in c or 'failed' in c:
            return 'bg-rose-50 text-rose-800 border-rose-300 ring-1 ring-rose-500/20'
        return 'bg-amber-50 text-amber-800 border-amber-300 ring-1 ring-amber-500/20'

    @property
    def active_tracking_url(self):
        if self.active_courier == 'STEADFAST':
            return "https://steadfast.com.bd/tracking"
        elif self.active_courier == 'PATHAO':
            cid = self.pathao_consignment_id
            return f"https://merchant.pathao.com/tracking?consignment_id={cid}" if cid else "https://merchant.pathao.com/tracking"
        return None

    @property
    def whatsapp_phone_international(self):
        """
        Formats customer phone into standard WhatsApp international format.
        Supports Bangladesh local numbers (e.g. 01712..., 018...) as well as
        international numbers with country codes (e.g. +1..., +44..., +971...).
        """
        raw = (self.customer_phone or '').strip()
        digits = ''.join(c for c in raw if c.isdigit())
        if not digits:
            return ''
        # If explicitly formatted with country code starting with + or 00
        if digits.startswith('00'): digits = digits[2:]
        if digits.startswith('88001') and len(digits) == 14: return '880' + digits[4:]
        if digits.startswith('01') and len(digits) == 11: return f"88{digits}"
        if (raw.startswith('+') or raw.startswith('00')) and not digits.startswith('0'):
            return digits
        # Bangladesh number starting with 880
        if digits.startswith('880'):
            return digits
        # Standard Bangladesh mobile: 11 digits starting with 01
        if digits.startswith('01') and len(digits) == 11:
            return f"88{digits}"
        # Bangladesh mobile without leading 0: 10 digits starting with 1
        if len(digits) == 10 and digits.startswith('1'):
            return f"880{digits}"
        # Local Bangladesh number with leading 0
        if digits.startswith('0'):
            return f"88{digits}"
        # If 10 or 11 digits without BD prefix, default to BD
        if len(digits) in (10, 11):
            return f"880{digits[-10:]}"
        # Otherwise, keep original digits for foreign numbers entered without +
        return digits

    def get_discount_breakdown(self):
        """
        Return a list of {'label': str, 'amount': Decimal} dicts describing
        the exact offer(s) that make up self.discount_amount.
        """
        total_disc = Decimal(str(self.discount_amount or '0.00'))
        if total_disc <= Decimal('0.00'):
            return []

        promo = PromotionSetting.get_settings()
        subtotal = Decimal(str(self.subtotal or '0.00'))

        # Calculate candidate advance payment discount (only if non-COD)
        adv_disc = Decimal('0.00')
        adv_label = promo.get_advance_payment_label() if promo else "Advance Payment Discount"
        if (self.payment_method or 'COD').strip().upper() != 'COD':
            adv_disc = promo.calculate_advance_payment_discount(subtotal, self.payment_method)
            # Fallback if advance payment offer was turned off after order placement
            if adv_disc <= Decimal('0.00') and subtotal > Decimal('0.00'):
                pct = promo.advance_payment_discount_percent or Decimal('5.00')
                if pct <= Decimal('0.00'):
                    pct = Decimal('5.00')
                from decimal import ROUND_HALF_UP
                inferred_adv = min(subtotal, (subtotal * pct) / Decimal('100.00')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
                if abs(total_disc - inferred_adv) <= Decimal('1.00') and not self.coupon_code:
                    adv_disc = total_disc
                    pct_str = str(int(pct)) if pct == int(pct) else f"{pct:.2f}".rstrip('0').rstrip('.')
                    adv_label = f"{pct_str}% Advance Payment OFF"

        # Calculate candidate bundle discount
        items_count = self.total_items_count if self.pk else 0
        bundle_disc = promo.calculate_discount(items_count, subtotal) if promo else Decimal('0.00')
        if (
            bundle_disc <= Decimal('0.00')
            and promo
            and promo.bundle_discount_amount > Decimal('0.00')
            and not self.coupon_code
        ):
            # Infer bundle discount for historical orders if bundle offer was later toggled off
            matches_bundle_qty = (
                items_count == promo.bundle_min_jars
                if promo.bundle_apply_mode == 'EXACT'
                else items_count >= promo.bundle_min_jars
            )
            if matches_bundle_qty and total_disc in (
                promo.bundle_discount_amount,
                promo.bundle_discount_amount + adv_disc,
            ):
                bundle_disc = promo.bundle_discount_amount
        bundle_label = promo.get_discount_label() if promo else "Bundle Offer Discount"

        coupon_label = f"Coupon ({self.coupon_code})" if self.coupon_code else ""

        # Exact single-source matches
        if adv_disc > Decimal('0.00') and total_disc == adv_disc:
            return [{'label': adv_label, 'amount': adv_disc}]

        if bundle_disc > Decimal('0.00') and total_disc == bundle_disc:
            return [{'label': bundle_label, 'amount': bundle_disc}]

        # Exact combined bundle + advance payment
        if bundle_disc > Decimal('0.00') and adv_disc > Decimal('0.00') and total_disc == (bundle_disc + adv_disc):
            return [
                {'label': bundle_label, 'amount': bundle_disc},
                {'label': adv_label, 'amount': adv_disc},
            ]

        # Coupon + advance payment (or bundle + coupon + advance)
        breakdown = []
        remaining = total_disc

        if bundle_disc > Decimal('0.00') and remaining >= bundle_disc and not (
            self.coupon_code and adv_disc > Decimal('0.00') and total_disc < (bundle_disc + adv_disc)
        ):
            breakdown.append({'label': bundle_label, 'amount': bundle_disc})
            remaining -= bundle_disc

        if adv_disc > Decimal('0.00') and remaining >= adv_disc:
            breakdown.append({'label': adv_label, 'amount': adv_disc})
            remaining -= adv_disc

        if remaining > Decimal('0.00'):
            if coupon_label:
                breakdown.append({'label': coupon_label, 'amount': remaining})
            elif not breakdown:
                breakdown.append({'label': 'Special Discount', 'amount': remaining})
            else:
                breakdown.append({'label': 'Extra Discount', 'amount': remaining})

        return breakdown

    def get_discount_label(self) -> str:
        """Return a concise combined label of applied discounts."""
        items = self.get_discount_breakdown()
        if not items:
            return ""
        return " + ".join(item['label'] for item in items)

    def _get_whatsapp_price_details_text(self):
        """
        Returns a concise, structured breakdown of the order financials:
        Subtotal, Delivery Fee, Discount (if any), Total Payable & Payment Status.
        """
        def _fmt(amt):
            if amt is None:
                return "0"
            try:
                dec = Decimal(str(amt))
                return f"{dec:.0f}" if dec == dec.to_integral() else f"{dec:.2f}"
            except Exception:
                return str(amt)

        lines = [
            f"• Subtotal: ৳{_fmt(self.subtotal)}",
            f"• Delivery Fee: ৳{_fmt(self.delivery_fee)}",
        ]
        for disc in self.get_discount_breakdown():
            lines.append(f"• {disc['label']}: -৳{_fmt(disc['amount'])}")

        if self.payment_status == 'PAID':
            pay_str = "Paid"
            if self.payment_method == 'BKASH_ONLINE':
                pay_str = "Paid via bKash Online"
            elif self.payment_method in ('BKASH', 'NAGAD'):
                pay_str = f"Paid via {self.get_payment_method_display()}"
            lines.append(f"• *Total Paid:* ৳{_fmt(self.total_amount)} ({pay_str})")
        else:
            lines.append(f"• *Total Payable:* ৳{_fmt(self.total_amount)} (Cash on Delivery)")

        return "\n".join(lines)

    def get_whatsapp_order_confirmation_message(self):
        """
        Generates order confirmation WhatsApp message with items, complete price breakdown,
        and review link.
        """
        items_list = []
        for itm in self.items.all():
            items_list.append(f"🥒 {itm.product_name} x {itm.quantity}")
        items_text = "\n".join(items_list) if items_list else "🥒 Pickpickles Homemade Jars"
        price_details = self._get_whatsapp_price_details_text()

        promo = PromotionSetting.get_settings()
        eta_days = promo.dhaka_eta_lower if getattr(self, 'delivery_zone', '') == 'INSIDE_DHAKA' else promo.outside_eta_lower

        msg = f"""🥒 *Pickpickles — Order Confirmation* 🎉

Dear *{self.customer_name}*,
Thank you! Your order *#{self.order_number}* has been received.

📋 *Items:*
{items_text}

💰 *Price Details:*
{price_details}

🚚 *Address:* {self.delivery_address}, {self.delivery_city}
⏳ *Estimated Delivery:* {eta_days} (fresh small-batch pack).

⭐ *Customer Reviews:* https://pickpickles.xyz/reviews/

Need any help? Just reply to this message! 💚
*Team Pickpickles* | 01794271523"""
        return msg.strip()

    @property
    def whatsapp_order_confirmation_url(self):
        """
        Direct WhatsApp link to send order confirmation message.
        """
        import urllib.parse
        phone = self.whatsapp_phone_international
        if not phone:
            return ''
        text = self.get_whatsapp_order_confirmation_message()
        encoded_text = urllib.parse.quote(text, safe='')
        return f"https://wa.me/{phone}?text={encoded_text}"

    def get_whatsapp_shipping_instruction_message(self):
        """
        Generates a short, crisp WhatsApp message when an order is handed over to courier.
        """
        items_list = []
        for itm in self.items.all():
            items_list.append(f"{itm.product_name} x {itm.quantity}")
        items_text = ", ".join(items_list) if items_list else "Pickpickles Homemade Jars"

        try:
            dec_total = Decimal(str(self.total_amount or 0))
            total_str = f"{dec_total:.0f}" if dec_total == dec_total.to_integral() else f"{dec_total:.2f}"
        except Exception:
            total_str = str(self.total_amount or 0)

        pay_label = "Paid" if self.payment_status == 'PAID' else "COD Payable"

        tracking_code = self.steadfast_tracking_code or self.pathao_tracking_code
        courier_name = self.get_courier_provider_display() if self.courier_provider else "Courier"
        tracking_line = f"📦 Tracking: {tracking_code} ({courier_name})\n" if tracking_code else ""

        msg = (
            f"🥒 *Pickpickles — Order Dispatched* 🚚\n\n"
            f"Hi *{self.customer_name}*, your order *#{self.order_number}* ({items_text}) has been handed over to courier!\n"
            f"{tracking_line}"
            f"💰 {pay_label}: ৳{total_str}\n\n"
            f"🧊 *Care:* Refrigerate on arrival & use a clean, dry spoon.\n"
            f"⭐ *Feedback:* https://pickpickles.xyz/reviews/\n"
            f"— *Team Pickpickles*"
        )
        return msg.strip()

    @property
    def whatsapp_shipping_instruction_url(self):
        """
        Generates direct WhatsApp API web link to send storage guidelines and feedback request to customer.
        """
        import urllib.parse
        phone = self.whatsapp_phone_international
        if not phone:
            return ''
        text = self.get_whatsapp_shipping_instruction_message()
        encoded_text = urllib.parse.quote(text, safe='')
        return f"https://wa.me/{phone}?text={encoded_text}"

    def get_whatsapp_feedback_message(self):
        """
        Generates a short, elegant review request WhatsApp message directing customers
        to leave reviews on both Website and Facebook for a 5% next-order discount.
        """
        msg = f"""🥒 *Pickpickles — Quick Review* ⭐

Dear *{self.customer_name}*,
We hope you enjoyed your handcrafted pickles! How was your experience with the taste & crunch?

⭐ *Please leave your review on BOTH our Website & Facebook (not here in chat):*
• 🌐 Website: https://pickpickles.xyz/reviews/
• 👍 Facebook: https://facebook.com/pickpickles07

🎁 *Special Reward:* Leave a review on *BOTH* our Website & Facebook to unlock *5% OFF* on your next order!

Thank you for supporting artisanal homemade pickles! 💚
*Team Pickpickles*"""
        return msg.strip()

    @property
    def whatsapp_feedback_url(self):
        """
        Direct WhatsApp link to request customer review & feedback.
        """
        import urllib.parse
        phone = self.whatsapp_phone_international
        if not phone:
            return ''
        text = self.get_whatsapp_feedback_message()
        encoded_text = urllib.parse.quote(text, safe='')
        return f"https://wa.me/{phone}?text={encoded_text}"

    def get_whatsapp_1month_review_request_message(self):
        """
        Generates a concise 1-month follow-up review request WhatsApp message
        directing customers to Website & Facebook for a 5% next-order discount.
        """
        msg = f"""🥒 *Pickpickles — We'd Love Your Review!* ⭐

Dear *{self.customer_name}*,
Hope your jars brought great flavor and crunch to your meals! 💚

⭐ *Please share your review on BOTH our Website & Facebook (not here in chat):*
• 🌐 Website: https://pickpickles.xyz/reviews/
• 👍 Facebook: https://facebook.com/pickpickles07

🎁 *Special Reward:* Review us on *BOTH* our Website & Facebook and get *5% OFF* on your next order!

Thank you for being part of Pickpickles!
*Team Pickpickles* | 01794271523"""
        return msg.strip()

    @property
    def whatsapp_1month_review_request_url(self):
        """
        Direct WhatsApp link to send 1-month review request message.
        """
        import urllib.parse
        phone = self.whatsapp_phone_international
        if not phone:
            return ''
        text = self.get_whatsapp_1month_review_request_message()
        encoded_text = urllib.parse.quote(text, safe='')
        return f"https://wa.me/{phone}?text={encoded_text}"


    def sync_pathao_status(self):
        """
        Syncs live consignment tracking status from Pathao Courier Developer API and updates order_status.
        """
        if not self.pathao_consignment_id:
            return None
        try:
            from store.pathao import PathaoCourierService
            service = PathaoCourierService()
            if not service.is_configured():
                return None
            res = service.get_order_info(self.pathao_consignment_id)
            if res.get('success') and res.get('data'):
                info = res['data']
                raw_status = str(info.get('order_status') or info.get('delivery_status') or info.get('order_status_slug') or '').strip()
                if raw_status:
                    self.pathao_order_status = raw_status
                    self.save(update_fields=['pathao_order_status'])
                    return raw_status
        except Exception:
            pass
        return self.pathao_order_status

    def sync_steadfast_status(self):
        """
        Syncs live consignment tracking status from Steadfast Courier API and updates order_status.
        """
        if not self.steadfast_consignment_id and not self.steadfast_tracking_code and not self.order_number:
            return None
        try:
            from store.steadfast import SteadfastCourierService
            service = SteadfastCourierService()
            if not service.is_configured():
                return None
            return service.sync_order_status(self)
        except Exception:
            pass
        return self.steadfast_order_status

    def sync_courier_status(self):
        """
        Automatically syncs status from whichever courier service the order was dispatched with.
        """
        if self.active_courier == 'STEADFAST':
            return self.sync_steadfast_status()
        elif self.active_courier == 'PATHAO':
            return self.sync_pathao_status()
        return None

    def __str__(self):
        return f"Order #{self.order_number} - {self.customer_name} (৳{self.total_amount})"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, related_name='order_items')
    product_name = models.CharField(max_length=200)
    jar_weight_grams = models.PositiveIntegerField(default=600)
    gross_weight_grams = models.PositiveIntegerField(default=850)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)
    total_price = models.DecimalField(max_digits=10, decimal_places=2)

    def save(self, *args, **kwargs):
        self.total_price = self.unit_price * self.quantity
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.quantity}x {self.product_name} in #{self.order.order_number}"


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviews')
    reviewer_name = models.CharField(max_length=100)
    reviewer_phone = models.CharField(max_length=30, blank=True, default="", help_text="Customer phone number for real customer verification (never shown publicly)")
    reviewer_location = models.CharField(max_length=100, default="Dhaka, BD")
    rating = models.PositiveSmallIntegerField(default=5)
    comment = models.TextField()
    image = models.ImageField(upload_to='reviews/', blank=True, null=True, help_text="Customer photo or screenshot")
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def image_url(self):
        if self.image:
            try:
                return self.image.url
            except Exception:
                return ""
        return ""

    def __str__(self):
        prod = f" on {self.product.name}" if self.product else ""
        return f"{self.reviewer_name}{prod} ({self.rating}★)"


class ComboPack(models.Model):
    """
    Dashboard-managed Mix & Match Combo / Ad Pack.
    Shown as a 1-click offer card right above the products when visitors arrive via
    /?pack=<slug>#pickle-menu or matching utm_content keywords (or for all visitors if enabled).
    """
    name = models.CharField(max_length=150, help_text="e.g. Burger & Sandwich Lovers 4-Jar Pack")
    slug = models.SlugField(unique=True, max_length=80, help_text="URL code for ?pack=<slug> (e.g. burger, dill, spice)")
    badge_text = models.CharField(max_length=60, default="🎁 4-Jar Combo", help_text="Left pill badge (e.g. 🍔 4-Jar Combo)")
    promo_badge_text = models.CharField(max_length=60, default="🚚 FREE Delivery", blank=True, help_text="Right accent badge (e.g. 🚚 FREE Delivery)")
    subtitle = models.CharField(max_length=255, blank=True, default="", help_text="Optional custom subtitle; auto-generated from jar names if left blank")
    products = models.ManyToManyField(Product, related_name='combo_packs', blank=True)
    utm_keywords = models.CharField(max_length=200, blank=True, default="", help_text="Optional comma-separated utm_content keywords (e.g. burger, sandwich)")
    is_active = models.BooleanField(default=True, db_index=True)
    show_for_all_visitors = models.BooleanField(default=False, help_text="If checked, shows on homepage for all visitors even without ?pack= link")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:80]
        else:
            self.slug = slugify(self.slug)[:80]
        super().save(*args, **kwargs)
        try:
            from django.core.cache import cache
            cache.delete("pkp_home_catalog_v1")
        except Exception:
            pass

    @property
    def active_products(self):
        return list(self.products.filter(is_in_stock=True).order_by('name'))

    @property
    def total_price(self):
        return sum(float(p.price_bdt or 0) for p in self.active_products)

    @property
    def jar_count(self):
        return len(self.active_products)

    @property
    def display_subtitle(self):
        if self.subtitle and self.subtitle.strip():
            return self.subtitle.strip()
        names = [p.name for p in self.active_products]
        return " • ".join(names)

    def matches_utm(self, utm_content):
        if not utm_content:
            return False
        low = utm_content.lower()
        if self.slug and self.slug.lower() in low:
            return True
        if self.utm_keywords:
            for kw in self.utm_keywords.split(','):
                kw = kw.strip().lower()
                if kw and kw in low:
                    return True
        return False

    def __str__(self):
        return f"{self.name} (?pack={self.slug})"



