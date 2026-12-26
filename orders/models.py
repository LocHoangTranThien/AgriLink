from decimal import Decimal
from django.conf import settings
from django.db import models


class Cart(models.Model):
    """Giỏ hàng gắn với người mua."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cart",
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Giỏ hàng của {self.user.username}"


class CartItem(models.Model):
    """Dòng hàng trong giỏ, mỗi sản phẩm xuất hiện tối đa 1 dòng."""

    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="cart_items",
    )
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["cart", "product"], name="unique_cart_product"),
            models.CheckConstraint(check=models.Q(quantity__gte=1), name="cart_item_qty_gte_1"),
        ]

    def __str__(self) -> str:
        return f"{self.product.sku} x {self.quantity}"


class Coupon(models.Model):
    """Mã giảm giá áp dụng khi thanh toán."""

    DISCOUNT_FIXED = "fixed"
    DISCOUNT_PERCENT = "percent"
    DISCOUNT_CHOICES = [
        (DISCOUNT_FIXED, "Giảm số tiền cố định (đ)"),
        (DISCOUNT_PERCENT, "Giảm theo phần trăm (%)"),
    ]

    code = models.CharField(max_length=32, unique=True)
    description = models.CharField(max_length=200, blank=True)
    discount_type = models.CharField(max_length=16, choices=DISCOUNT_CHOICES, default=DISCOUNT_FIXED)
    discount_value = models.PositiveIntegerField()
    min_order_amount = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Mã giảm giá"
        verbose_name_plural = "Mã giảm giá"

    def calculate_discount(self, subtotal: int) -> int:
        if not self.is_active or subtotal < self.min_order_amount:
            return 0
        if self.discount_type == self.DISCOUNT_PERCENT:
            return min(subtotal, int(subtotal * self.discount_value / 100))
        return min(subtotal, int(self.discount_value))

    def __str__(self) -> str:
        return self.code


class Order(models.Model):
    """Đơn hàng tách theo từng nhà bán, tách biệt trạng thái đơn và trạng thái tiền."""

    SOURCE_DIRECT = "direct"
    SOURCE_GROUP_BUY = "group_buy"
    SOURCE_RFQ = "rfq"
    SOURCE_CHOICES = [
        (SOURCE_DIRECT, "Mua trực tiếp"),
        (SOURCE_GROUP_BUY, "Chốt đợt gom HTX"),
        (SOURCE_RFQ, "Từ yêu cầu báo giá (RFQ)"),
    ]

    DELIVERY_DOOR = "door_to_door"
    DELIVERY_HTX = "htx_pickup"
    DELIVERY_CHOICES = [
        (DELIVERY_DOOR, "Giao tận nơi"),
        (DELIVERY_HTX, "Giao tập trung tại điểm HTX"),
    ]

    PAYMENT_COD = "cod"
    PAYMENT_TRANSFER = "bank_transfer"
    PAYMENT_METHOD_CHOICES = [
        (PAYMENT_COD, "Thanh toán khi nhận hàng (COD)"),
        (PAYMENT_TRANSFER, "Chuyển khoản"),
    ]

    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_SHIPPING = "shipping"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    ORDER_STATUS_CHOICES = [
        (STATUS_PENDING, "Chờ nhà bán xác nhận"),
        (STATUS_CONFIRMED, "Đã xác nhận"),
        (STATUS_SHIPPING, "Đang giao hàng"),
        (STATUS_COMPLETED, "Hoàn tất"),
        (STATUS_CANCELLED, "Đã hủy"),
    ]

    PAY_UNPAID = "unpaid"
    PAY_PENDING_VERIFY = "pending_verification"
    PAY_PAID = "paid"
    PAY_MISMATCHED = "mismatched"
    PAY_REFUNDED = "refunded"
    PAYMENT_STATUS_CHOICES = [
        (PAY_UNPAID, "Chưa thu tiền"),
        (PAY_PENDING_VERIFY, "Chờ kiểm tra đối soát"),
        (PAY_PAID, "Đã thu tiền"),
        (PAY_MISMATCHED, "Sai số tiền - Chờ kiểm tra"),
        (PAY_REFUNDED, "Đã hoàn tiền"),
    ]

    order_code = models.CharField(max_length=32, unique=True)
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    vendor = models.ForeignKey(
        "catalog.Vendor",
        on_delete=models.PROTECT,
        related_name="orders",
    )
    source_type = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_DIRECT)
    group_buy = models.ForeignKey(
        "groupbuy.GroupBuyCampaign",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    delivery_mode = models.CharField(max_length=20, choices=DELIVERY_CHOICES, default=DELIVERY_DOOR)
    delivery_address = models.TextField()
    receiver_name = models.CharField(max_length=120)
    receiver_phone = models.CharField(max_length=20)
    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default=PAYMENT_COD,
    )
    order_status = models.CharField(
        max_length=20,
        choices=ORDER_STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    payment_status = models.CharField(
        max_length=24,
        choices=PAYMENT_STATUS_CHOICES,
        default=PAY_UNPAID,
    )
    subtotal_amount = models.PositiveIntegerField()
    shipping_fee = models.PositiveIntegerField(default=0)
    discount_amount = models.PositiveIntegerField(default=0)
    coupon_code = models.CharField(max_length=32, blank=True)
    total_amount = models.PositiveIntegerField()
    commission_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("3.00"),
    )
    commission_amount = models.PositiveIntegerField(default=0)
    idempotency_key = models.CharField(max_length=64, null=True, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Đơn hàng"
        verbose_name_plural = "Đơn hàng"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["idempotency_key", "vendor"],
                condition=models.Q(idempotency_key__isnull=False),
                name="unique_order_idempotency_per_vendor",
            )
        ]

    def total_bags(self) -> int:
        return sum(item.quantity for item in self.items.all())

    def cost_per_bag(self) -> int:
        bags = self.total_bags()
        if bags <= 0:
            return 0
        return round(self.total_amount / bags)

    def __str__(self) -> str:
        return f"{self.order_code} - {self.vendor.name}"


class OrderItem(models.Model):
    """Chi tiết đơn hàng lưu đơn giá snapshot tại thời điểm chốt."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    product_name_snapshot = models.CharField(max_length=200)
    sku_snapshot = models.CharField(max_length=40)
    quantity = models.PositiveIntegerField()
    unit_price = models.PositiveIntegerField()
    line_total = models.PositiveIntegerField()

    def __str__(self) -> str:
        return f"{self.order.order_code}: {self.sku_snapshot} x {self.quantity}"


class PaymentTransaction(models.Model):
    """Lịch sử đối soát thanh toán thử nghiệm (chống thông báo lặp bằng callback_event_id)."""

    RESULT_MATCHED = "matched"
    RESULT_MISMATCHED = "mismatched"
    RESULT_DUPLICATE = "duplicate_ignored"
    RESULT_CHOICES = [
        (RESULT_MATCHED, "Khớp mã và số tiền"),
        (RESULT_MISMATCHED, "Sai lệch số tiền - Chờ kiểm tra"),
        (RESULT_DUPLICATE, "Thông báo lặp - Đã bỏ qua"),
    ]

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="payment_transactions",
    )
    reference_code = models.CharField(max_length=64)
    callback_event_id = models.CharField(max_length=64, unique=True)
    expected_amount = models.PositiveIntegerField()
    received_amount = models.PositiveIntegerField()
    result = models.CharField(max_length=24, choices=RESULT_CHOICES)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Giao dịch đối soát thanh toán"
        verbose_name_plural = "Giao dịch đối soát thanh toán"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.reference_code} ({self.get_result_display()})"


class Complaint(models.Model):
    """Khiếu nại theo mã đơn hàng (M14 & Chương 3 Slide 28)."""

    REASON_SHORT = "short_quantity"
    REASON_DAMAGED = "damaged"
    REASON_WRONG_SPEC = "wrong_spec"
    REASON_PAYMENT = "payment_issue"
    REASON_OTHER = "other"
    REASON_CHOICES = [
        (REASON_SHORT, "Giao thiếu số lượng bao"),
        (REASON_DAMAGED, "Rách bao / ẩm mốc / hư hỏng"),
        (REASON_WRONG_SPEC, "Sai quy cách hoặc nguồn gốc"),
        (REASON_PAYMENT, "Chênh lệch đối soát thanh toán"),
        (REASON_OTHER, "Vấn đề khác"),
    ]

    STATUS_OPEN = "open"
    STATUS_INVESTIGATING = "investigating"
    STATUS_RESOLVED = "resolved"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Mới tiếp nhận"),
        (STATUS_INVESTIGATING, "Đang đối chiếu chứng từ"),
        (STATUS_RESOLVED, "Đã xử lý xong"),
    ]

    order_code = models.CharField(max_length=32)
    order = models.ForeignKey(
        Order,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="complaints",
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="complaints",
    )
    reporter_name = models.CharField(max_length=120)
    reporter_phone = models.CharField(max_length=20)
    reason = models.CharField(max_length=24, choices=REASON_CHOICES, default=REASON_SHORT)
    description = models.TextField()
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_OPEN)
    resolution_note = models.TextField(blank=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="handled_complaints",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Khiếu nại đơn hàng"
        verbose_name_plural = "Khiếu nại đơn hàng"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Khiếu nại {self.order_code} ({self.get_status_display()})"


class RFQRequest(models.Model):
    """Yêu cầu báo giá cho đơn hàng lớn / HTX (Mục 1.3 & 6.3)."""

    STATUS_REQUESTED = "requested"
    STATUS_QUOTED = "quoted"
    STATUS_ACCEPTED = "accepted"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_REQUESTED, "Chờ nhà bán báo giá"),
        (STATUS_QUOTED, "Nhà bán đã gửi báo giá"),
        (STATUS_ACCEPTED, "HTX đã chấp nhận & tạo đơn"),
        (STATUS_REJECTED, "Đã từ chối / Hết hạn"),
    ]

    rfq_code = models.CharField(max_length=32, unique=True)
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="rfq_requests",
    )
    vendor = models.ForeignKey(
        "catalog.Vendor",
        on_delete=models.CASCADE,
        related_name="rfq_requests",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="rfq_requests",
    )
    quantity = models.PositiveIntegerField()
    delivery_location = models.CharField(max_length=255)
    desired_delivery_date = models.DateField()
    buyer_note = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_REQUESTED)
    quoted_unit_price = models.PositiveIntegerField(null=True, blank=True)
    quoted_shipping_fee = models.PositiveIntegerField(null=True, blank=True)
    quote_valid_until = models.DateField(null=True, blank=True)
    vendor_note = models.TextField(blank=True)
    converted_order = models.ForeignKey(
        Order,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="source_rfqs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Yêu cầu báo giá (RFQ)"
        verbose_name_plural = "Yêu cầu báo giá (RFQ)"
        ordering = ["-created_at", "-id"]

    def estimated_total(self) -> int:
        if self.quoted_unit_price is None:
            return 0
        ship = self.quoted_shipping_fee or 0
        return self.quoted_unit_price * self.quantity + ship

    def __str__(self) -> str:
        return f"{self.rfq_code} - {self.product.name} ({self.quantity} bao)"
