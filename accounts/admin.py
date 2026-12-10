from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from accounts.models import User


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
