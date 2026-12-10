from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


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
        ordering = ["name"]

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
