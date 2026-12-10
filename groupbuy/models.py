from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone


class GroupBuyCampaign(models.Model):
    """Đợt gom đơn mua chung tại hợp tác xã (HTX)."""

    STATUS_OPEN = "open"
    STATUS_CONFIRMING = "confirming"
    STATUS_CLOSED_SUCCESS = "closed_success"
    STATUS_CLOSED_EXPIRED = "closed_expired"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Đang mở đăng ký"),
        (STATUS_CONFIRMING, "Đạt ngưỡng - Mở xác nhận"),
        (STATUS_CLOSED_SUCCESS, "Đã chốt đợt & tạo đơn"),
        (STATUS_CLOSED_EXPIRED, "Hết hạn chưa đủ ngưỡng"),
    ]

    code = models.CharField(max_length=32, unique=True)
    vendor = models.ForeignKey(
        "catalog.Vendor",
        on_delete=models.CASCADE,
        related_name="group_buys",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="group_buys",
    )
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    group_unit_price = models.PositiveIntegerField(default=265000)
    shipping_fee_per_household = models.PositiveIntegerField(default=15000)
    pickup_point = models.CharField(max_length=255)
    min_threshold_qty = models.PositiveIntegerField(default=100)
    deadline = models.DateTimeField()
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_OPEN)
    description = models.TextField(blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Đợt gom đơn HTX"
        verbose_name_plural = "Đợt gom đơn HTX"
        ordering = ["-created_at", "-id"]

    @property
    def registered_qty(self) -> int:
        agg = self.participations.aggregate(total=Sum("registered_qty"))
        return int(agg["total"] or 0)

    @property
    def confirmed_qty(self) -> int:
        agg = self.participations.filter(is_confirmed=True).aggregate(total=Sum("confirmed_qty"))
        return int(agg["total"] or 0)

    @property
    def remaining_to_threshold(self) -> int:
        return max(0, self.min_threshold_qty - self.registered_qty)

    @property
    def remaining_to_confirm(self) -> int:
        return max(0, self.min_threshold_qty - self.confirmed_qty)

    @property
    def progress_percent(self) -> int:
        if self.min_threshold_qty <= 0:
            return 100
        return min(100, round(self.registered_qty * 100 / self.min_threshold_qty))

    @property
    def confirm_progress_percent(self) -> int:
        if self.min_threshold_qty <= 0:
            return 100
        return min(100, round(self.confirmed_qty * 100 / self.min_threshold_qty))

    @property
    def is_expired_by_time(self) -> bool:
        return timezone.now() > self.deadline

    @property
    def is_closed(self) -> bool:
        return self.status in (self.STATUS_CLOSED_SUCCESS, self.STATUS_CLOSED_EXPIRED)

    def __str__(self) -> str:
        return f"{self.code} - {self.title}"


class GroupBuyParticipation(models.Model):
    """Lượt đăng ký và xác nhận của từng hộ trong một đợt gom (ràng buộc duy nhất cặp đợt-hộ)."""

    campaign = models.ForeignKey(
        GroupBuyCampaign,
        on_delete=models.CASCADE,
        related_name="participations",
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_buy_participations",
    )
    registered_qty = models.PositiveIntegerField()
    confirmed_qty = models.PositiveIntegerField(default=0)
    is_confirmed = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    order = models.ForeignKey(
        "orders.Order",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="group_buy_participations",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Hộ tham gia đợt gom"
        verbose_name_plural = "Hộ tham gia đợt gom"
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "buyer"],
                name="unique_campaign_buyer_participation",
            ),
            models.CheckConstraint(
                check=models.Q(registered_qty__gte=1),
                name="groupbuy_registered_qty_gte_1",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.campaign.code} - {self.buyer.username}: {self.registered_qty} bao"
