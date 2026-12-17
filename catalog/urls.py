from django.urls import path
from catalog.views import (
    admin_moderation_view,
    compare_products_view,
    product_create_view,
    product_detail_view,
    product_edit_view,
    product_list_view,
    submit_vendor_review_view,
    vendor_dashboard_view,
    vendor_detail_view,
    vendor_ranking_view,
)

app_name = "catalog"

urlpatterns = [
    path("", product_list_view, name="product_list"),
    path("so-sanh/", compare_products_view, name="compare"),
    path("xep-hang-nha-ban/", vendor_ranking_view, name="vendor_ranking"),
    path("gian-hang/<slug:slug>/", vendor_detail_view, name="vendor_detail"),
    path("danh-gia/<str:order_code>/", submit_vendor_review_view, name="submit_vendor_review"),
    path("nha-ban/", vendor_dashboard_view, name="vendor_dashboard"),
    path("nha-ban/them-san-pham/", product_create_view, name="product_create"),
    path("nha-ban/sua-san-pham/<int:product_id>/", product_edit_view, name="product_edit"),
    path("quan-tri/", admin_moderation_view, name="admin_moderation"),
    path("<slug:slug>/", product_detail_view, name="product_detail"),
]
