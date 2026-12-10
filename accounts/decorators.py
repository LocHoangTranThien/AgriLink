from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def seller_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_seller and not request.user.is_platform_admin:
            raise PermissionDenied("Chỉ tài khoản nhà sản xuất/gian hàng mới được truy cập.")
        return view_func(request, *args, **kwargs)

    return _wrapped


def admin_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_platform_admin:
            raise PermissionDenied("Chỉ quản trị viên sàn mới được truy cập.")
        return view_func(request, *args, **kwargs)

    return _wrapped
