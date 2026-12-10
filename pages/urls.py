from django.urls import path
from pages.views import guide_group_buy_view, home_view, policies_view

app_name = "pages"

urlpatterns = [
    path("", home_view, name="home"),
    path("huong-dan-mua-chung-htx/", guide_group_buy_view, name="guide_group_buy"),
    path("chinh-sach/", policies_view, name="policies"),
]
