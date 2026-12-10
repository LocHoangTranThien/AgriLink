from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Tài khoản dùng chung cho người mua, nhà sản xuất (nhà bán) và quản trị viên."""

    ROLE_BUYER = "buyer"
    ROLE_SELLER = "seller"
    ROLE_ADMIN = "admin"
    ROLE_CHOICES = [
        (ROLE_BUYER, "Người mua (Nông dân / Trang trại / HTX)"),
        (ROLE_SELLER, "Nhà sản xuất / Gian hàng"),
        (ROLE_ADMIN, "Quản trị viên sàn"),
    ]

    BUYER_HOUSEHOLD = "household"
    BUYER_FARM = "farm"
    BUYER_COOP = "coop"
    BUYER_TYPE_CHOICES = [
        (BUYER_HOUSEHOLD, "Hộ nông dân (B2C)"),
        (BUYER_FARM, "Trang trại (B2B)"),
        (BUYER_COOP, "Hợp tác xã - HTX (B2B)"),
    ]

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_BUYER)
    buyer_type = models.CharField(
        max_length=20,
        choices=BUYER_TYPE_CHOICES,
        default=BUYER_HOUSEHOLD,
    )
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    cooperative_name = models.CharField(
        max_length=150,
        blank=True,
        help_text="Tên hợp tác xã hoặc trang trại (nếu có).",
    )

    @property
    def is_buyer(self) -> bool:
        return self.role == self.ROLE_BUYER

    @property
    def is_seller(self) -> bool:
        return self.role == self.ROLE_SELLER

    @property
    def is_platform_admin(self) -> bool:
        return self.role == self.ROLE_ADMIN or self.is_superuser

    def __str__(self) -> str:
        full_name = self.get_full_name().strip() or self.username
        return f"{full_name} ({self.get_role_display()})"
