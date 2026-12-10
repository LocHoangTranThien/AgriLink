from django import forms
from orders.models import Complaint, Order, RFQRequest


class CheckoutForm(forms.Form):
    receiver_name = forms.CharField(
        max_length=120,
        label="Người nhận hàng",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    receiver_phone = forms.CharField(
        max_length=20,
        label="Số điện thoại liên hệ",
        widget=forms.TextInput(attrs={"class": "form-control", "type": "tel", "autocomplete": "tel"}),
    )
    delivery_mode = forms.ChoiceField(
        choices=Order.DELIVERY_CHOICES,
        label="Hình thức nhận hàng",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    delivery_address = forms.CharField(
        label="Địa chỉ giao / Điểm tập kết HTX",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )
    payment_method = forms.ChoiceField(
        choices=[(Order.PAYMENT_COD, "Trả tiền mặt khi nhận hàng"), (Order.PAYMENT_TRANSFER, "Chuyển khoản mô phỏng có mã tham chiếu")],
        label="Phương thức thanh toán",
        widget=forms.RadioSelect,
        initial=Order.PAYMENT_COD,
    )
    coupon_code = forms.CharField(
        required=False,
        max_length=32,
        label="Mã giảm giá (nếu có, VD: HTX20K hoặc MUAHE5)",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "HTX20K"}),
    )
    note = forms.CharField(
        required=False,
        label="Ghi chú đơn hàng",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )
    idempotency_key = forms.CharField(widget=forms.HiddenInput())


class ComplaintForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ["order_code", "reporter_name", "reporter_phone", "reason", "description"]
        labels = {
            "order_code": "Mã đơn hàng (VD: AGL-...)",
            "reporter_name": "Họ tên người gửi",
            "reporter_phone": "Số điện thoại",
            "reason": "Nhóm vấn đề",
            "description": "Mô tả chi tiết & chứng từ/biên nhận",
        }
        widgets = {
            "order_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "AGL-20261210-..."}),
            "reporter_name": forms.TextInput(attrs={"class": "form-control"}),
            "reporter_phone": forms.TextInput(attrs={"class": "form-control"}),
            "reason": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }


class RFQCreateForm(forms.ModelForm):
    class Meta:
        model = RFQRequest
        fields = ["product", "quantity", "delivery_location", "desired_delivery_date", "buyer_note"]
        labels = {
            "product": "Sản phẩm cần báo giá",
            "quantity": "Số lượng dự kiến (bao)",
            "delivery_location": "Địa điểm nhận hàng (kho HTX / trang trại)",
            "desired_delivery_date": "Hạn giao mong muốn",
            "buyer_note": "Yêu cầu bổ sung",
        }
        widgets = {
            "product": forms.Select(attrs={"class": "form-select"}),
            "quantity": forms.NumberInput(attrs={"class": "form-control", "min": 10}),
            "delivery_location": forms.TextInput(attrs={"class": "form-control"}),
            "desired_delivery_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "buyer_note": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }
