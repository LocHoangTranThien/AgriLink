from django.urls import path
from accounts.views import (
    AgriLoginView,
    AgriLogoutView,
    forgot_password_view,
    gmail_oauth_callback_view,
    gmail_oauth_disconnect_view,
    gmail_oauth_start_view,
    gmail_oauth_test_view,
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
    path("gmail-oauth/ket-noi/", gmail_oauth_start_view, name="gmail_oauth_start"),
    path("gmail-oauth/callback/", gmail_oauth_callback_view, name="gmail_oauth_callback"),
    path("gmail-oauth/ngat-ket-noi/", gmail_oauth_disconnect_view, name="gmail_oauth_disconnect"),
    path("gmail-oauth/gui-thu/", gmail_oauth_test_view, name="gmail_oauth_test"),
]
