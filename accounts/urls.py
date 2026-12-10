from django.urls import path
from accounts.views import AgriLoginView, AgriLogoutView, profile_view, register_view

app_name = "accounts"

urlpatterns = [
    path("dang-nhap/", AgriLoginView.as_view(), name="login"),
    path("dang-xuat/", AgriLogoutView.as_view(), name="logout"),
    path("dang-ky/", register_view, name="register"),
    path("ho-so/", profile_view, name="profile"),
]
