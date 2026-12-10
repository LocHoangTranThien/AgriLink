from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render

from accounts.forms import AgriLoginForm, AgriRegistrationForm, ProfileUpdateForm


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
