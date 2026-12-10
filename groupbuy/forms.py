from django import forms
from django.utils.text import slugify
import uuid

from catalog.models import Product
from groupbuy.models import GroupBuyCampaign


class GroupBuyCampaignForm(forms.ModelForm):
    class Meta:
        model = GroupBuyCampaign
        fields = [
            "product",
            "title",
            "group_unit_price",
            "shipping_fee_per_household",
            "pickup_point",
            "min_threshold_qty",
            "deadline",
            "description",
        ]
        labels = {
            "product": "Sản phẩm mở đợt gom",
            "title": "Tên đợt gom đơn tại HTX",
            "group_unit_price": "Giá nhóm ưu đãi (đ/bao)",
            "shipping_fee_per_household": "Phí giao tập kết HTX mỗi hộ (đ)",
            "pickup_point": "Điểm tập kết nhận hàng HTX",
            "min_threshold_qty": "Ngưỡng tối thiểu để chốt (bao)",
            "deadline": "Hạn chốt đăng ký",
            "description": "Mô tả quy tắc chốt & giao nhận",
        }
        widgets = {
            "product": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "group_unit_price": forms.NumberInput(attrs={"class": "form-control"}),
            "shipping_fee_per_household": forms.NumberInput(attrs={"class": "form-control"}),
            "pickup_point": forms.TextInput(attrs={"class": "form-control"}),
            "min_threshold_qty": forms.NumberInput(attrs={"class": "form-control"}),
            "deadline": forms.DateTimeInput(attrs={"class": "form-control", "type": "datetime-local"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, vendor=None, **kwargs):
        super().__init__(*args, **kwargs)
        if vendor is not None:
            self.fields["product"].queryset = Product.objects.filter(vendor=vendor, is_active=True)

    def save(self, vendor, commit=True):
        obj = super().save(commit=False)
        obj.vendor = vendor
        if not obj.code:
            obj.code = f"GOM-{uuid.uuid4().hex[:6].upper()}"
        if not obj.slug:
            base = slugify(obj.title) or obj.code.lower()
            slug = base
            idx = 1
            while GroupBuyCampaign.objects.filter(slug=slug).exists():
                idx += 1
                slug = f"{base}-{idx}"
            obj.slug = slug
        if commit:
            obj.save()
        return obj
