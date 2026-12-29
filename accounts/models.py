from datetime import timedelta
import hashlib
import hmac
import secrets
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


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


class PasswordResetOTP(models.Model):
    """Mã OTP 6 số gửi qua email để đặt lại mật khẩu."""

    EXPIRY_MINUTES = 10
    MAX_ATTEMPTS = 5

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="password_reset_otps",
    )
    email = models.EmailField()
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    is_used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Mã OTP quên mật khẩu"
        verbose_name_plural = "Mã OTP quên mật khẩu"
        ordering = ["-created_at", "-id"]

    @staticmethod
    def hash_code(user_id: int, raw_code: str) -> str:
        payload = f"{settings.SECRET_KEY}:{user_id}:{raw_code.strip()}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @classmethod
    def issue_for_user(cls, user: User) -> tuple["PasswordResetOTP", str]:
        cls.objects.filter(user=user, is_used=False).update(is_used=True)
        raw_code = f"{secrets.randbelow(1000000):06d}"
        otp = cls.objects.create(
            user=user,
            email=user.email,
            code_hash=cls.hash_code(user.id, raw_code),
            expires_at=timezone.now() + timedelta(minutes=cls.EXPIRY_MINUTES),
        )
        return otp, raw_code

    def is_expired(self) -> bool:
        return timezone.now() > self.expires_at

    def verify_code(self, raw_code: str) -> bool:
        if self.is_used or self.is_expired() or self.attempts >= self.MAX_ATTEMPTS:
            return False
        expected = self.code_hash
        provided = self.hash_code(self.user_id, raw_code)
        if hmac.compare_digest(expected, provided):
            return True
        self.attempts += 1
        if self.attempts >= self.MAX_ATTEMPTS:
            self.is_used = True
        self.save(update_fields=["attempts", "is_used"])
        return False

    def __str__(self) -> str:
        return f"OTP {self.email} ({'Đã dùng' if self.is_used else 'Đang hiệu lực'})"


class GmailOAuthCredential(models.Model):
    """Lưu refresh_token sau khi quản trị viên ủy quyền tài khoản Gmail gửi OTP."""

    sender_email = models.EmailField(blank=True)
    refresh_token = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Thông tin Gmail OAuth"
        verbose_name_plural = "Thông tin Gmail OAuth"

    def __str__(self) -> str:
        return self.sender_email or "Gmail OAuth đã kết nối"
