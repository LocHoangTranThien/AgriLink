import secrets
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import admin_required
from accounts.email_backend import (
    build_gmail_auth_url,
    exchange_code_for_tokens,
    fetch_gmail_profile_email,
)
from accounts.forms import (
    AgriLoginForm,
    AgriRegistrationForm,
    ForgotPasswordRequestForm,
    ProfileUpdateForm,
    ResetPasswordWithOTPForm,
)
from accounts.models import GmailOAuthCredential, PasswordResetOTP, User


class AgriLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = AgriLoginForm
    redirect_authenticated_user = True


class AgriLogoutView(LogoutView):
    next_page = "pages:home"


def register_view(request):
    if request.user.is_authenticated:
        return redirect("pages:home")
    if request.method == "POST":
        form = AgriRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            if user.is_seller:
                messages.info(
                    request,
                    "Đăng ký gian hàng thành công! Quản trị viên sẽ duyệt gian hàng trước khi sản phẩm hiển thị công khai.",
                )
                return redirect("catalog:vendor_dashboard")
            messages.success(request, "Đăng ký tài khoản AgriLink thành công.")
            return redirect("pages:home")
    else:
        form = AgriRegistrationForm()
    return render(request, "accounts/register.html", {"form": form})


@login_required
def profile_view(request):
    if request.method == "POST":
        form = ProfileUpdateForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Đã cập nhật hồ sơ cá nhân.")
            return redirect("accounts:profile")
    else:
        form = ProfileUpdateForm(instance=request.user)
    return render(request, "accounts/profile.html", {"form": form})


def _send_otp_for_email(email: str) -> None:
    users = User.objects.filter(email__iexact=email.strip(), is_active=True).order_by("id")
    for user in users:
        _, raw_code = PasswordResetOTP.issue_for_user(user)
        send_mail(
            subject="[AgriLink] Mã OTP đặt lại mật khẩu",
            message=(
                f"Xin chào {user.get_full_name().strip() or user.username},\n\n"
                f"Mã OTP để đặt lại mật khẩu tài khoản AgriLink của bạn là: {raw_code}\n"
                f"Mã có hiệu lực trong {PasswordResetOTP.EXPIRY_MINUTES} phút. "
                "Không chia sẻ mã này cho bất kỳ ai.\n\n"
                "Trân trọng,\nAgriLink"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )


def forgot_password_view(request):
    """Bước 1 quên mật khẩu: nhập email để nhận mã OTP 6 số."""
    if request.user.is_authenticated:
        return redirect("accounts:profile")
    if request.method == "POST":
        form = ForgotPasswordRequestForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data["email"].strip()
            try:
                _send_otp_for_email(email)
            except Exception:
                messages.error(request, "Không thể gửi email OTP lúc này. Vui lòng kiểm tra cấu hình email hoặc thử lại sau.")
                return render(request, "accounts/forgot_password.html", {"form": form})
            request.session["password_reset_email"] = email
            messages.success(
                request,
                f"Nếu email {email} tồn tại trên hệ thống, mã OTP 6 số đã được gửi (hiệu lực {PasswordResetOTP.EXPIRY_MINUTES} phút).",
            )
            return redirect("accounts:reset_password_otp")
    else:
        form = ForgotPasswordRequestForm()
    return render(request, "accounts/forgot_password.html", {"form": form})


def reset_password_otp_view(request):
    """Bước 2 quên mật khẩu: nhập OTP từ email và đặt mật khẩu mới."""
    if request.user.is_authenticated:
        return redirect("accounts:profile")

    saved_email = request.session.get("password_reset_email", "")
    if request.method == "POST":
        if request.POST.get("action") == "resend":
            resend_email = (request.POST.get("email") or saved_email).strip()
            if resend_email:
                try:
                    _send_otp_for_email(resend_email)
                except Exception:
                    messages.error(request, "Không thể gửi lại email OTP lúc này.")
                    return redirect("accounts:reset_password_otp")
                request.session["password_reset_email"] = resend_email
                messages.info(request, f"Đã gửi lại mã OTP mới tới email {resend_email} (nếu tồn tại trong hệ thống).")
            return redirect("accounts:reset_password_otp")

        form = ResetPasswordWithOTPForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data["email"].strip()
            otp_code = form.cleaned_data["otp_code"]
            new_password = form.cleaned_data["new_password1"]

            user = User.objects.filter(email__iexact=email, is_active=True).order_by("id").first()
            otp = (
                PasswordResetOTP.objects.filter(user=user, is_used=False).order_by("-created_at", "-id").first()
                if user
                else None
            )
            if not user or not otp:
                form.add_error("otp_code", "Mã OTP không hợp lệ hoặc chưa được yêu cầu cho email này.")
            elif otp.is_expired():
                otp.is_used = True
                otp.save(update_fields=["is_used"])
                form.add_error("otp_code", "Mã OTP đã hết hạn. Vui lòng gửi lại mã mới.")
            elif not otp.verify_code(otp_code):
                if otp.is_used:
                    form.add_error("otp_code", "Bạn đã nhập sai quá số lần cho phép. Vui lòng gửi lại mã OTP mới.")
                else:
                    remaining = PasswordResetOTP.MAX_ATTEMPTS - otp.attempts
                    form.add_error("otp_code", f"Mã OTP chưa đúng (còn {remaining} lần thử).")
            else:
                user.set_password(new_password)
                user.save(update_fields=["password"])
                otp.is_used = True
                otp.save(update_fields=["is_used"])
                request.session.pop("password_reset_email", None)
                messages.success(request, "Đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới.")
                return redirect("accounts:login")
    else:
        form = ResetPasswordWithOTPForm(initial={"email": saved_email})

    return render(
        request,
        "accounts/reset_password_otp.html",
        {
            "form": form,
            "saved_email": saved_email,
        },
    )


@admin_required
def gmail_oauth_start_view(request):
    """Chuyển hướng quản trị viên sang Google để cấp quyền gửi email qua Gmail API."""
    if not settings.GMAIL_CLIENT_ID or not settings.GMAIL_CLIENT_SECRET:
        messages.error(request, "Chưa cấu hình GMAIL_CLIENT_ID và GMAIL_CLIENT_SECRET trong .env.")
        return redirect("catalog:admin_moderation")

    state = secrets.token_urlsafe(24)
    redirect_uri = request.build_absolute_uri(reverse("accounts:gmail_oauth_callback"))
    request.session["gmail_oauth_state"] = state
    request.session["gmail_oauth_redirect_uri"] = redirect_uri
    return redirect(build_gmail_auth_url(redirect_uri=redirect_uri, state=state))


@admin_required
def gmail_oauth_callback_view(request):
    """Nhận mã ủy quyền từ Google, đổi lấy refresh_token và lưu vào CSDL."""
    error = request.GET.get("error")
    if error:
        messages.error(request, f"Google từ chối cấp quyền Gmail: {error}")
        return redirect("catalog:admin_moderation")

    state = request.GET.get("state", "")
    expected_state = request.session.pop("gmail_oauth_state", "")
    redirect_uri = request.session.pop(
        "gmail_oauth_redirect_uri",
        request.build_absolute_uri(reverse("accounts:gmail_oauth_callback")),
    )
    if not state or state != expected_state:
        messages.error(request, "Phiên xác thực Google OAuth không hợp lệ (sai state). Vui lòng thử lại.")
        return redirect("catalog:admin_moderation")

    code = (request.GET.get("code") or "").strip()
    if not code:
        messages.error(request, "Không nhận được mã code từ Google.")
        return redirect("catalog:admin_moderation")

    try:
        token_data = exchange_code_for_tokens(code=code, redirect_uri=redirect_uri)
    except Exception as exc:
        messages.error(request, f"Lỗi đổi mã OAuth lấy token: {exc}")
        return redirect("catalog:admin_moderation")

    refresh_token = (token_data.get("refresh_token") or "").strip()
    access_token = (token_data.get("access_token") or "").strip()
    if not refresh_token:
        existing = GmailOAuthCredential.objects.order_by("-updated_at", "-id").first()
        if existing and existing.refresh_token:
            refresh_token = existing.refresh_token
        else:
            messages.error(
                request,
                "Google không trả về refresh_token. Hãy thu hồi quyền ứng dụng trong tài khoản Google rồi kết nối lại.",
            )
            return redirect("catalog:admin_moderation")

    sender_email = fetch_gmail_profile_email(access_token) if access_token else ""
    GmailOAuthCredential.objects.all().delete()
    GmailOAuthCredential.objects.create(sender_email=sender_email, refresh_token=refresh_token)
    messages.success(
        request,
        f"Đã kết nối Gmail API thành công ({sender_email or 'tài khoản Google'}). Hệ thống đã sẵn sàng gửi OTP về email!",
    )
    return redirect("catalog:admin_moderation")


@admin_required
@require_POST
def gmail_oauth_disconnect_view(request):
    GmailOAuthCredential.objects.all().delete()
    messages.info(request, "Đã ngắt kết nối tài khoản Gmail OAuth.")
    return redirect("catalog:admin_moderation")


@admin_required
@require_POST
def gmail_oauth_test_view(request):
    target_email = (request.POST.get("test_email") or request.user.email or "").strip()
    if not target_email:
        messages.error(request, "Vui lòng nhập email nhận thư thử nghiệm.")
        return redirect("catalog:admin_moderation")
    try:
        send_mail(
            subject="[AgriLink] Kiểm tra kết nối gửi OTP qua Gmail API",
            message="Xin chào,\n\nĐây là email kiểm tra kết nối Gmail API OAuth 2.0 từ hệ thống AgriLink.\nMã OTP thử nghiệm: 123456.",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[target_email],
            fail_silently=False,
        )
        messages.success(request, f"Đã gửi email kiểm tra tới {target_email} qua Gmail API!")
    except Exception as exc:
        messages.error(request, f"Gửi email thử thất bại: {exc}")
    return redirect("catalog:admin_moderation")
