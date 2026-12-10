from django.urls import path
from groupbuy.views import (
    campaign_create_view,
    campaign_detail_view,
    campaign_list_view,
    close_campaign_view,
    confirm_view,
    participate_view,
)

app_name = "groupbuy"

urlpatterns = [
    path("", campaign_list_view, name="campaign_list"),
    path("mo-dot/", campaign_create_view, name="campaign_create"),
    path("<slug:slug>/", campaign_detail_view, name="campaign_detail"),
    path("<slug:slug>/dang-ky/", participate_view, name="participate"),
    path("<slug:slug>/xac-nhan/", confirm_view, name="confirm"),
    path("<slug:slug>/chot-dot/", close_campaign_view, name="close_campaign"),
]
