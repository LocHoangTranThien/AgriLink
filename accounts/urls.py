from django.urls import path
from accounts.views import (
    AgriLoginView,
    AgriLogoutView,
    forgot_password_view,
    profile_view,
    register_view,
    reset_password_otp_view,
)

app_name = "accounts"

urlpatterns = [
    path("dang-nhap/", AgriLoginView.as_view(), name="login"),
    path("dang-xuat/", AgriLogoutView.as_view(), name="logout"),
    path("dang-ky/", register_view, name="register"),
    path("ho-so/", profile_view, name="profile"),
    path("quen-mat-khau/", forgot_password_view, name="forgot_password"),
    path("dat-lai-mat-khau/", reset_password_otp_view, name="reset_password_otp"),
]
