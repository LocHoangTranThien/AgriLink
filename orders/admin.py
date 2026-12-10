from django.contrib import admin
from orders.models import (
    Cart,
    CartItem,
    Complaint,
    Coupon,
    Order,
    OrderItem,
    PaymentTransaction,
    RFQRequest,
)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product", "product_name_snapshot", "sku_snapshot", "quantity", "unit_price", "line_total")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_code",
        "buyer",
        "vendor",
        "source_type",
        "order_status",
        "payment_status",
        "total_amount",
        "created_at",
    )
    list_filter = ("order_status", "payment_status", "source_type", "payment_method", "vendor")
    search_fields = ("order_code", "buyer__username", "receiver_name", "receiver_phone")
    inlines = [OrderItemInline]


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ("code", "discount_type", "discount_value", "min_order_amount", "is_active")


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ("reference_code", "order", "expected_amount", "received_amount", "result", "created_at")
    list_filter = ("result",)


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("order_code", "reporter_name", "reason", "status", "created_at")
    list_filter = ("status", "reason")


@admin.register(RFQRequest)
class RFQRequestAdmin(admin.ModelAdmin):
    list_display = ("rfq_code", "buyer", "vendor", "product", "quantity", "status", "desired_delivery_date")
    list_filter = ("status", "vendor")


admin.site.register(Cart)
admin.site.register(CartItem)
