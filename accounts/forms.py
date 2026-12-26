from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.password_validation import validate_password
from django.utils.text import slugify

from accounts.models import User
from catalog.models import Vendor


class AgriRegistrationForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=[
            (User.ROLE_BUYER, "Người mua (Nông dân / Trang trại / HTX)"),
            (User.ROLE_SELLER, "Nhà sản xuất / Mở gian hàng"),
        ],
        label="Vai trò tham gia",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    buyer_type = forms.ChoiceField(
        choices=User.BUYER_TYPE_CHOICES,
        label="Đối tượng mua (nếu là người mua)",
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    vendor_name = forms.CharField(
        required=False,
        label="Tên gian hàng / Nhà máy (nếu đăng ký nhà bán)",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "VD: Nhà máy Hữu cơ Đồng Bằng"}),
    )
    vendor_province = forms.CharField(
        required=False,
        label="Tỉnh/Thành phố nhà máy",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "VD: Cần Thơ"}),
    )

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
            "address",
            "cooperative_name",
            "role",
            "buyer_type",
        ]
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "address": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "cooperative_name": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("password1", "password2"):
            self.fields[name].widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("role") == User.ROLE_SELLER and not (cleaned.get("vendor_name") or "").strip():
            self.add_error("vendor_name", "Vui lòng nhập tên gian hàng khi đăng ký làm nhà sản xuất.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = self.cleaned_data["role"]
        user.buyer_type = self.cleaned_data.get("buyer_type") or User.BUYER_HOUSEHOLD
        if commit:
            user.save()
            if user.role == User.ROLE_SELLER:
                v_name = self.cleaned_data["vendor_name"].strip()
                base_slug = slugify(v_name) or f"vendor-{user.id}"
                slug = base_slug
                idx = 1
                while Vendor.objects.filter(slug=slug).exists():
                    idx += 1
                    slug = f"{base_slug}-{idx}"
                Vendor.objects.create(
                    code=f"NCC-{user.id:04d}",
                    owner=user,
                    name=v_name,
                    slug=slug,
                    province=(self.cleaned_data.get("vendor_province") or "ĐBSCL").strip(),
                    address=user.address,
                    phone=user.phone,
                    is_approved=False,
                )
        return user


class AgriLoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"class": "form-control", "placeholder": "Tên đăng nhập"})
        self.fields["password"].widget.attrs.update({"class": "form-control", "placeholder": "Mật khẩu"})


class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone", "address", "cooperative_name", "buyer_type"]
        labels = {
            "first_name": "Tên",
            "last_name": "Họ và tên đệm",
            "email": "Email",
            "phone": "Số điện thoại",
            "address": "Địa chỉ nhận hàng",
            "cooperative_name": "Tên HTX / Trang trại (nếu có)",
            "buyer_type": "Nhóm đối tượng",
        }
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "address": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "cooperative_name": forms.TextInput(attrs={"class": "form-control"}),
            "buyer_type": forms.Select(attrs={"class": "form-select"}),
        }


class ForgotPasswordRequestForm(forms.Form):
    email = forms.EmailField(
        label="Email đã đăng ký tài khoản",
        widget=forms.EmailInput(
            attrs={"class": "form-control", "placeholder": "VD: nongdan@agrilink.vn", "autocomplete": "email"}
        ),
    )


class ResetPasswordWithOTPForm(forms.Form):
    email = forms.EmailField(
        label="Email tài khoản",
        widget=forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"}),
    )
    otp_code = forms.CharField(
        max_length=6,
        min_length=6,
        label="Mã OTP (6 chữ số từ email)",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Nhập 6 chữ số OTP",
                "inputmode": "numeric",
                "maxlength": "6",
                "autocomplete": "one-time-code",
            }
        ),
    )
    new_password1 = forms.CharField(
        label="Mật khẩu mới",
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label="Nhập lại mật khẩu mới",
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )

    def clean_otp_code(self):
        code = (self.cleaned_data.get("otp_code") or "").strip()
        if not code.isdigit() or len(code) != 6:
            raise forms.ValidationError("Mã OTP phải gồm đúng 6 chữ số.")
        return code

    def clean(self):
        cleaned = super().clean()
        pw1 = cleaned.get("new_password1")
        pw2 = cleaned.get("new_password2")
        if pw1 and pw2 and pw1 != pw2:
            self.add_error("new_password2", "Hai mật khẩu mới chưa khớp.")
        elif pw1:
            validate_password(pw1)
        return cleaned
