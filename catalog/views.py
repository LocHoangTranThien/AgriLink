from decimal import Decimal, InvalidOperation
from django.core.paginator import Paginator
from django.utils import timezone
from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import admin_required, seller_required
from catalog.forms import CategoryForm, ProductWithTiersForm
from catalog.models import Category, Product, Vendor
from catalog.pricing import calculate_tier_pricing, get_sorted_tiers
from groupbuy.models import GroupBuyCampaign


def product_list_view(request):
    """Danh mục sản phẩm có lọc theo từ khóa, danh mục, quy cách bao, nhà bán."""
    q = (request.GET.get("q") or "").strip()
    cat_slug = (request.GET.get("danh_muc") or "").strip()
    vendor_slug = (request.GET.get("nha_ban") or "").strip()
    weight = (request.GET.get("quy_cach") or "").strip()

    products = (
        Product.objects.filter(is_active=True, vendor__is_approved=True)
        .select_related("vendor", "category")
        .prefetch_related("price_tiers")
    )

    if q:
        products = products.filter(
            Q(name__icontains=q)
            | Q(origin__icontains=q)
            | Q(npk_or_nutrient_info__icontains=q)
            | Q(vendor__name__icontains=q)
            | Q(sku__icontains=q)
        )
    active_category = None
    if cat_slug:
        active_category = Category.objects.filter(slug=cat_slug).first()
        if active_category:
            products = products.filter(category=active_category)
    if vendor_slug:
        products = products.filter(vendor__slug=vendor_slug)
    if weight:
        try:
            products = products.filter(bag_weight_kg=Decimal(weight))
        except InvalidOperation:
            pass

    has_filters = any([q, cat_slug, vendor_slug, weight])
    categories = (
        Category.objects.filter(products__is_active=True, products__vendor__is_approved=True)
        .distinct()
        .order_by("code", "name")
    )
    vendors = Vendor.objects.filter(is_approved=True).order_by("name")

    raw_weights = (
        Product.objects.filter(is_active=True, vendor__is_approved=True)
        .values_list("bag_weight_kg", flat=True)
        .distinct()
        .order_by("bag_weight_kg")
    )
    weight_options = []
    for w in raw_weights:
        val_str = format(w.normalize(), "f")
        if "." in val_str:
            val_str = val_str.rstrip("0").rstrip(".")
        if w < Decimal("1"):
            grams = int(w * 1000)
            label = f"{grams} g / ml"
        else:
            label = f"{val_str} kg / lít"
        weight_options.append({"value": val_str, "label": label})

    products = products.order_by("category__code", "name")
    total_count = products.count()
    paginator = Paginator(products, 24)
    page_obj = paginator.get_page(request.GET.get("trang"))

    product_cards = []
    for p in page_obj.object_list:
        tiers = get_sorted_tiers(p)
        product_cards.append(
            {
                "product": p,
                "tiers": tiers,
                "min_price": min(t["unit_price"] for t in tiers),
                "max_price": max(t["unit_price"] for t in tiers),
            }
        )

    query_params = request.GET.copy()
    query_params.pop("trang", None)

    return render(
        request,
        "catalog/product_list.html",
        {
            "product_cards": product_cards,
            "page_obj": page_obj,
            "total_count": total_count,
            "query_string": query_params.urlencode(),
            "categories": categories,
            "vendors": vendors,
            "weight_options": weight_options,
            "active_category": active_category,
            "filters": {
                "q": q,
                "danh_muc": cat_slug,
                "nha_ban": vendor_slug,
                "quy_cach": weight,
            },
            "has_filters": has_filters,
        },
    )


def product_detail_view(request, slug: str):
    """Chi tiết sản phẩm: quy cách, nhà sản xuất, nguồn gốc, tồn kho, bậc giá, cách nhận hàng."""
    product = get_object_or_404(
        Product.objects.select_related("vendor", "category").prefetch_related("price_tiers"),
        slug=slug,
        is_active=True,
        vendor__is_approved=True,
    )
    tiers = get_sorted_tiers(product)
    initial_pricing = calculate_tier_pricing(product, 1)
    open_campaigns = GroupBuyCampaign.objects.filter(
        product=product,
        status__in=[GroupBuyCampaign.STATUS_OPEN, GroupBuyCampaign.STATUS_CONFIRMING], deadline__gte=timezone.now(),
    ).order_by("deadline")

    return render(
        request,
        "catalog/product_detail.html",
        {
            "product": product,
            "tiers": tiers,
            "initial_pricing": initial_pricing,
            "open_campaigns": open_campaigns,
        },
    )


def compare_products_view(request):
    """So sánh hai sản phẩm vật tư nông nghiệp (ưu tiên mặc định hai bao 25 kg cùng quy cách)."""
    all_products = list(
        Product.objects.filter(is_active=True, vendor__is_approved=True)
        .select_related("vendor", "category")
        .prefetch_related("price_tiers")
        .order_by("category__code", "id")
    )
    default_pool = [p for p in all_products if p.bag_weight_kg == Decimal("25")] or all_products
    left_id = request.GET.get("left")
    right_id = request.GET.get("right")

    left_product = next((p for p in all_products if str(p.id) == left_id), default_pool[0] if default_pool else None)
    default_right = default_pool[1] if len(default_pool) > 1 else left_product
    right_product = next((p for p in all_products if str(p.id) == right_id), default_right)

    def summarize(prod):
        if not prod:
            return None
        return {
            "product": prod,
            "tiers": get_sorted_tiers(prod),
            "price_1": calculate_tier_pricing(prod, 1)["unit_price"],
            "price_10": calculate_tier_pricing(prod, 10)["unit_price"],
            "price_50": calculate_tier_pricing(prod, 50)["unit_price"],
            "total_10_door": calculate_tier_pricing(prod, 10)["subtotal"] + prod.shipping_fee_per_order,
        }

    return render(
        request,
        "catalog/compare.html",
        {
            "all_25kg": all_products,
            "left": summarize(left_product),
            "right": summarize(right_product),
        },
    )


@seller_required
def vendor_dashboard_view(request):
    """Trang quản lý của nhà bán: chỉ xem và sửa sản phẩm của gian hàng mình."""
    vendor = getattr(request.user, "vendor", None)
    if not vendor:
        raise Http404("Tài khoản chưa gắn gian hàng.")
    products = vendor.products.select_related("category").prefetch_related("price_tiers").order_by("-id")
    return render(
        request,
        "catalog/vendor_dashboard.html",
        {
            "vendor": vendor,
            "products": products,
        },
    )


@seller_required
def product_create_view(request):
    vendor = getattr(request.user, "vendor", None)
    if not vendor:
        raise Http404("Tài khoản chưa gắn gian hàng.")
    if request.method == "POST":
        form = ProductWithTiersForm(request.POST)
        if form.is_valid():
            product = form.save(vendor=vendor)
            messages.success(request, f"Đã tạo sản phẩm '{product.name}' cùng 3 bậc giá sỉ.")
            return redirect("catalog:vendor_dashboard")
    else:
        form = ProductWithTiersForm()
    return render(request, "catalog/product_form.html", {"form": form, "vendor": vendor, "is_edit": False})


@seller_required
def product_edit_view(request, product_id: int):
    vendor = getattr(request.user, "vendor", None)
    if not vendor:
        raise Http404("Tài khoản chưa gắn gian hàng.")
    # M03: Một nhà bán chỉ sửa được dữ liệu của mình.
    product = get_object_or_404(Product, pk=product_id, vendor=vendor)
    if request.method == "POST":
        form = ProductWithTiersForm(request.POST, instance=product)
        if form.is_valid():
            form.save(vendor=vendor)
            messages.success(request, f"Đã cập nhật sản phẩm '{product.name}'.")
            return redirect("catalog:vendor_dashboard")
    else:
        form = ProductWithTiersForm(instance=product)
    return render(
        request,
        "catalog/product_form.html",
        {"form": form, "vendor": vendor, "product": product, "is_edit": True},
    )


@admin_required
def admin_moderation_view(request):
    """Quản trị viên duyệt gian hàng và quản lý danh mục (M04)."""
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "toggle_vendor":
            vendor = get_object_or_404(Vendor, pk=request.POST.get("vendor_id"))
            vendor.is_approved = not vendor.is_approved
            vendor.save(update_fields=["is_approved"])
            state = "đã duyệt" if vendor.is_approved else "tạm khóa"
            messages.success(request, f"Gian hàng '{vendor.name}' {state}.")
            return redirect("catalog:admin_moderation")
        if action == "create_category":
            cat_form = CategoryForm(request.POST)
            if cat_form.is_valid():
                cat = cat_form.save()
                messages.success(request, f"Đã thêm danh mục '{cat.name}'.")
                return redirect("catalog:admin_moderation")
    else:
        cat_form = CategoryForm()

    vendors = Vendor.objects.select_related("owner").order_by("is_approved", "name")
    categories = Category.objects.all()
    return render(
        request,
        "catalog/admin_moderation.html",
        {
            "vendors": vendors,
            "categories": categories,
            "cat_form": cat_form,
        },
    )
