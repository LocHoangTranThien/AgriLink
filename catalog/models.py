from decimal import Decimal
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count, FloatField, Q, Value
from django.db.models.functions import Coalesce


class Category(models.Model):
    """Danh mục sản phẩm vật tư nông nghiệp."""

    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField(blank=True)
    meta_title = models.CharField(max_length=160, blank=True)
    meta_description = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name = "Danh mục"
        verbose_name_plural = "Danh mục"
        ordering = ["code", "name"]

    def __str__(self) -> str:
        return self.name


class Vendor(models.Model):
    """Gian hàng của nhà sản xuất được quản trị viên duyệt."""

    code = models.CharField(max_length=32, unique=True)
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vendor",
    )
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True)
    province = models.CharField(max_length=100)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    business_license = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Gian hàng nhà sản xuất"
        verbose_name_plural = "Gian hàng nhà sản xuất"
        ordering = ["name"]

    def __str__(self) -> str:
        status = "Đã duyệt" if self.is_approved else "Chờ duyệt"
        return f"{self.name} ({status})"

    @property
    def rating_summary(self) -> dict:
        cached = getattr(self, "_rating_summary_cache", None)
        if cached is not None:
            return cached
        agg = self.reviews.aggregate(
            avg_rating=Coalesce(Avg("rating"), Value(0.0), output_field=FloatField()),
            avg_delivery=Coalesce(Avg("delivery_rating"), Value(0.0), output_field=FloatField()),
            avg_quality=Coalesce(Avg("quality_rating"), Value(0.0), output_field=FloatField()),
            review_count=Count("id"),
        )
        completed_orders = self.orders.filter(order_status="completed").count()
        summary = {
            "avg_rating": round(float(agg["avg_rating"] or 0.0), 1),
            "avg_delivery": round(float(agg["avg_delivery"] or 0.0), 1),
            "avg_quality": round(float(agg["avg_quality"] or 0.0), 1),
            "review_count": int(agg["review_count"] or 0),
            "completed_orders_count": completed_orders,
        }
        self._rating_summary_cache = summary
        return summary


def attach_vendor_ratings(vendors) -> dict[int, dict]:
    """Nạp hàng loạt điểm đánh giá và số đơn hoàn tất cho danh sách Vendor để tránh N+1 query."""
    vendor_list = list(vendors)
    if not vendor_list:
        return {}
    vendor_ids = [v.id for v in vendor_list]
    review_rows = (
        VendorReview.objects.filter(vendor_id__in=vendor_ids)
        .values("vendor_id")
        .annotate(
            avg_rating=Coalesce(Avg("rating"), Value(0.0), output_field=FloatField()),
            avg_delivery=Coalesce(Avg("delivery_rating"), Value(0.0), output_field=FloatField()),
            avg_quality=Coalesce(Avg("quality_rating"), Value(0.0), output_field=FloatField()),
            review_count=Count("id"),
        )
    )
    review_map = {row["vendor_id"]: row for row in review_rows}

    from orders.models import Order

    order_rows = (
        Order.objects.filter(vendor_id__in=vendor_ids, order_status=Order.STATUS_COMPLETED)
        .values("vendor_id")
        .annotate(completed_count=Count("id"))
    )
    order_map = {row["vendor_id"]: row["completed_count"] for row in order_rows}

    summaries = {}
    for v in vendor_list:
        r = review_map.get(v.id, {})
        summary = {
            "avg_rating": round(float(r.get("avg_rating") or 0.0), 1),
            "avg_delivery": round(float(r.get("avg_delivery") or 0.0), 1),
            "avg_quality": round(float(r.get("avg_quality") or 0.0), 1),
            "review_count": int(r.get("review_count") or 0),
            "completed_orders_count": int(order_map.get(v.id, 0)),
        }
        v._rating_summary_cache = summary
        summaries[v.id] = summary
    return summaries


class Product(models.Model):
    """Sản phẩm vật tư nông nghiệp (ưu tiên phân hữu cơ đóng bao 25 kg)."""

    sku = models.CharField(max_length=40, unique=True)
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="products")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    bag_weight_kg = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        default=Decimal("25.000"),
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    unit_label = models.CharField(max_length=40, default="bao 25 kg")
    origin = models.CharField(max_length=150)
    npk_or_nutrient_info = models.CharField(max_length=200, blank=True)
    delivery_methods = models.CharField(
        max_length=200,
        default="Giao tận nơi hoặc tập kết tại HTX",
    )
    stock = models.PositiveIntegerField(default=0)
    base_price = models.PositiveIntegerField(default=300000)
    shipping_fee_per_order = models.PositiveIntegerField(default=60000)
    image_url = models.CharField(max_length=255, blank=True)
    image_alt = models.CharField(max_length=200, blank=True)
    meta_title = models.CharField(max_length=160, blank=True)
    meta_description = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Sản phẩm"
        verbose_name_plural = "Sản phẩm"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.vendor.name})"

    def get_effective_alt(self) -> str:
        return self.image_alt or f"{self.name} {self.unit_label} - {self.vendor.name}"

    def get_display_image_url(self) -> str:
        raw = (self.image_url or "").strip()
        if not raw:
            return "/static/img/bag-organic-green.svg"
        if raw.startswith(("/", "http://", "https://")):
            return raw
        media_prefix = settings.MEDIA_URL.rstrip("/")
        return f"{media_prefix}/{raw.lstrip('/')}"

    def format_weight(self) -> str:
        normalized = self.bag_weight_kg.normalize()
        text = format(normalized, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text

    @property
    def unit_noun(self) -> str:
        parts = (self.unit_label or "").strip().split()
        return parts[0] if parts else "bao"


class PriceTier(models.Model):
    """Bậc giá sỉ theo số lượng cho từng sản phẩm."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="price_tiers")
    min_qty = models.PositiveIntegerField()
    max_qty = models.PositiveIntegerField(null=True, blank=True)
    unit_price = models.PositiveIntegerField()

    class Meta:
        verbose_name = "Bậc giá sỉ"
        verbose_name_plural = "Bậc giá sỉ"
        ordering = ["min_qty"]
        constraints = [
            models.CheckConstraint(check=models.Q(min_qty__gte=1), name="price_tier_min_qty_gte_1"),
        ]

    def label(self) -> str:
        noun = self.product.unit_noun if self.product_id else "bao"
        if self.max_qty:
            return f"{self.min_qty}–{self.max_qty} {noun}"
        return f"Từ {self.min_qty} {noun}"

    def __str__(self) -> str:
        return f"{self.product.sku}: {self.label()} -> {self.unit_price:,}đ"


class VendorReview(models.Model):
    """Đánh giá thực tế của người mua dành cho gian hàng sau khi đơn hoàn tất."""

    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="reviews")
    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="review",
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vendor_reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="Điểm hài lòng chung (1–5 sao).",
    )
    delivery_rating = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="Điểm giao hàng đúng hẹn (1–5 sao).",
    )
    quality_rating = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="Điểm chất lượng sản phẩm & bao bì (1–5 sao).",
    )
    comment = models.TextField(blank=True)
    seller_reply = models.TextField(blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Đánh giá nhà bán"
        verbose_name_plural = "Đánh giá nhà bán"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                check=models.Q(rating__gte=1) & models.Q(rating__lte=5),
                name="vendor_review_rating_1_5",
            ),
            models.CheckConstraint(
                check=models.Q(delivery_rating__gte=1) & models.Q(delivery_rating__lte=5),
                name="vendor_review_delivery_1_5",
            ),
            models.CheckConstraint(
                check=models.Q(quality_rating__gte=1) & models.Q(quality_rating__lte=5),
                name="vendor_review_quality_1_5",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.vendor.name} - {self.rating}★ ({self.order.order_code})"
