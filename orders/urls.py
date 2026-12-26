from django.urls import path
from orders.views import (
    admin_orders_view,
    cart_add_view,
    cart_detail_view,
    cart_remove_view,
    cart_update_view,
    change_payment_method_view,
    checkout_view,
    complaints_manage_view,
    order_detail_view,
    order_list_view,
    payment_test_console_view,
    rfq_list_view,
    vendor_order_update_view,
    vendor_orders_view,
)

app_name = "orders"

urlpatterns = [
    path("gio-hang/", cart_detail_view, name="cart_detail"),
    path("gio-hang/them/<int:product_id>/", cart_add_view, name="cart_add"),
    path("gio-hang/cap-nhat/<int:item_id>/", cart_update_view, name="cart_update"),
    path("gio-hang/xoa/<int:item_id>/", cart_remove_view, name="cart_remove"),
    path("thanh-toan/", checkout_view, name="checkout"),
    path("cua-toi/", order_list_view, name="order_list"),
    path("quan-tri/", admin_orders_view, name="admin_orders"),
    path("nha-ban/", vendor_orders_view, name="vendor_orders"),
    path("nha-ban/<str:order_code>/cap-nhat/", vendor_order_update_view, name="vendor_order_update"),
    path("thanh-toan-thu/", payment_test_console_view, name="payment_test_console"),
    path("thanh-toan-thu/<str:order_code>/", payment_test_console_view, name="payment_test_order"),
    path("bao-gia-rfq/", rfq_list_view, name="rfq_list"),
    path("khieu-nai/", complaints_manage_view, name="complaints_manage"),
    path("<str:order_code>/doi-thanh-toan/", change_payment_method_view, name="change_payment_method"),
    path("<str:order_code>/", order_detail_view, name="order_detail"),
]
