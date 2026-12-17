from django.contrib import admin
from catalog.models import Category, PriceTier, Product, Vendor, VendorReview


class PriceTierInline(admin.TabularInline):
    model = PriceTier
    extra = 1


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "owner", "province", "is_approved", "created_at")
    list_filter = ("is_approved", "province")
    search_fields = ("code", "name", "owner__username")
    actions = ["approve_vendors"]

    @admin.action(description="Duyệt các gian hàng đã chọn")
    def approve_vendors(self, request, queryset):
        queryset.update(is_approved=True)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "vendor", "category", "bag_weight_kg", "stock", "base_price", "is_active")
    list_filter = ("category", "vendor", "is_active")
    search_fields = ("sku", "name", "origin")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [PriceTierInline]


@admin.register(VendorReview)
class VendorReviewAdmin(admin.ModelAdmin):
    list_display = ("vendor", "order", "buyer", "rating", "delivery_rating", "quality_rating", "created_at")
    list_filter = ("rating", "vendor")
    search_fields = ("order__order_code", "buyer__username", "vendor__name", "comment")
