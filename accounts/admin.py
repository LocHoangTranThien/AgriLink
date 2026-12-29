from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from accounts.models import GmailOAuthCredential, PasswordResetOTP, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "role", "buyer_type", "phone", "is_active")
    list_filter = ("role", "buyer_type", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "Thông tin AgriLink",
            {"fields": ("role", "buyer_type", "phone", "address", "cooperative_name")},
        ),
    )


@admin.register(PasswordResetOTP)
class PasswordResetOTPAdmin(admin.ModelAdmin):
    list_display = ("email", "user", "expires_at", "attempts", "is_used", "created_at")
    list_filter = ("is_used",)
    search_fields = ("email", "user__username")


@admin.register(GmailOAuthCredential)
class GmailOAuthCredentialAdmin(admin.ModelAdmin):
    list_display = ("sender_email", "updated_at")
