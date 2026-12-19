from django import forms
from django.utils.text import slugify

from catalog.models import Category, PriceTier, Product, Vendor, VendorReview


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["code", "name", "description", "meta_title", "meta_description"]
        labels = {
            "code": "Mã danh mục",
            "name": "Tên danh mục",
            "description": "Mô tả",
            "meta_title": "Tiêu đề SEO",
            "meta_description": "Mô tả SEO",
        }
        widgets = {
            "code": forms.TextInput(attrs={"class": "form-control", "placeholder": "VD: CAT-HUUCO"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "meta_title": forms.TextInput(attrs={"class": "form-control"}),
            "meta_description": forms.TextInput(attrs={"class": "form-control"}),
        }

    def save(self, commit=True):
        obj = super().save(commit=False)
        if not obj.slug:
            base = slugify(obj.name) or obj.code.lower()
            slug = base
            idx = 1
            while Category.objects.filter(slug=slug).exclude(pk=obj.pk).exists():
                idx += 1
                slug = f"{base}-{idx}"
            obj.slug = slug
        if commit:
            obj.save()
        return obj


class ProductWithTiersForm(forms.ModelForm):
    tier1_price = forms.IntegerField(
        min_value=1000,
        initial=300000,
        label="Giá bậc 1 (1–9 bao)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    tier2_price = forms.IntegerField(
        min_value=1000,
        initial=285000,
        label="Giá bậc 2 (10–49 bao)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    tier3_price = forms.IntegerField(
        min_value=1000,
        initial=270000,
        label="Giá bậc 3 (Từ 50 bao)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )

    class Meta:
        model = Product
        fields = [
            "sku",
            "category",
            "name",
            "bag_weight_kg",
            "unit_label",
            "origin",
            "npk_or_nutrient_info",
            "delivery_methods",
            "stock",
            "shipping_fee_per_order",
            "image_alt",
            "meta_title",
            "meta_description",
            "description",
            "is_active",
        ]
        labels = {
            "sku": "Mã SKU sản phẩm",
            "category": "Danh mục",
            "name": "Tên sản phẩm",
            "bag_weight_kg": "Khối lượng quy đổi (kg)",
            "unit_label": "Đơn vị hiển thị",
            "origin": "Nguồn gốc công bố",
            "npk_or_nutrient_info": "Chỉ tiêu dinh dưỡng / Thành phần",
            "delivery_methods": "Cách nhận hàng",
            "stock": "Số lượng tồn kho (bao)",
            "shipping_fee_per_order": "Phí giao tận nơi mẫu (đ/đơn)",
            "image_alt": "Văn bản thay thế ảnh (SEO alt)",
            "meta_title": "Tiêu đề SEO (<title>)",
            "meta_description": "Mô tả SEO (<meta description>)",
            "description": "Mô tả chi tiết",
            "is_active": "Đang mở bán",
        }
        widgets = {
            "sku": forms.TextInput(attrs={"class": "form-control"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "bag_weight_kg": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "unit_label": forms.TextInput(attrs={"class": "form-control"}),
            "origin": forms.TextInput(attrs={"class": "form-control"}),
            "npk_or_nutrient_info": forms.TextInput(attrs={"class": "form-control"}),
            "delivery_methods": forms.TextInput(attrs={"class": "form-control"}),
            "stock": forms.NumberInput(attrs={"class": "form-control"}),
            "shipping_fee_per_order": forms.NumberInput(attrs={"class": "form-control"}),
            "image_alt": forms.TextInput(attrs={"class": "form-control"}),
            "meta_title": forms.TextInput(attrs={"class": "form-control"}),
            "meta_description": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.order_by("code", "name")
        self.fields["category"].empty_label = None
        if self.instance and self.instance.pk:
            tiers = list(self.instance.price_tiers.order_by("min_qty"))
            if len(tiers) >= 1:
                self.fields["tier1_price"].initial = tiers[0].unit_price
            if len(tiers) >= 2:
                self.fields["tier2_price"].initial = tiers[1].unit_price
            if len(tiers) >= 3:
                self.fields["tier3_price"].initial = tiers[2].unit_price

    def save(self, vendor: Vendor, commit: bool = True) -> Product:
        product = super().save(commit=False)
        product.vendor = vendor
        product.base_price = self.cleaned_data["tier1_price"]
        if not product.image_url:
            product.image_url = "/static/img/bag-organic-green.svg"
        if not product.slug:
            base_slug = slugify(f"{product.name}-{product.format_weight()}kg") or product.sku.lower()
            slug = base_slug
            idx = 1
            while Product.objects.filter(slug=slug).exclude(pk=product.pk).exists():
                idx += 1
                slug = f"{base_slug}-{idx}"
            product.slug = slug
        if commit:
            product.save()
            product.price_tiers.all().delete()
            PriceTier.objects.create(product=product, min_qty=1, max_qty=9, unit_price=self.cleaned_data["tier1_price"])
            PriceTier.objects.create(product=product, min_qty=10, max_qty=49, unit_price=self.cleaned_data["tier2_price"])
            PriceTier.objects.create(product=product, min_qty=50, max_qty=None, unit_price=self.cleaned_data["tier3_price"])
        return product


RATING_CHOICES = [
    (5, "5 sao - Rất hài lòng"),
    (4, "4 sao - Hài lòng"),
    (3, "3 sao - Bình thường"),
    (2, "2 sao - Chưa đạt"),
    (1, "1 sao - Kém"),
]


class VendorReviewForm(forms.ModelForm):
    rating = forms.TypedChoiceField(
        choices=RATING_CHOICES,
        coerce=int,
        label="Đánh giá chung nhà bán",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    delivery_rating = forms.TypedChoiceField(
        choices=RATING_CHOICES,
        coerce=int,
        label="Giao nhận & đúng hẹn",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    quality_rating = forms.TypedChoiceField(
        choices=RATING_CHOICES,
        coerce=int,
        label="Chất lượng vật tư & bao bì",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    class Meta:
        model = VendorReview
        fields = ["rating", "delivery_rating", "quality_rating", "comment"]
        labels = {
            "comment": "Nhận xét thực tế về nhà sản xuất / giao hàng",
        }
        widgets = {
            "comment": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "VD: Bao 25 kg đóng gói kỹ, giao đúng hẹn về kho HTX, phân tơi khô...",
                }
            ),
        }


class SellerReplyForm(forms.Form):
    seller_reply = forms.CharField(
        max_length=1000,
        label="Phản hồi của gian hàng",
        widget=forms.Textarea(
            attrs={
                "class": "form-control form-control-sm",
                "rows": 2,
                "placeholder": "Cảm ơn bà con / HTX đã tin dùng...",
            }
        ),
    )
