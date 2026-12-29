from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Avg, Count, FloatField, Q, Value
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import admin_required, seller_required
from catalog.forms import CategoryForm, ProductWithTiersForm, SellerReplyForm, VendorReviewForm
from catalog.models import Category, Product, Vendor, VendorReview, attach_vendor_ratings
from catalog.pricing import calculate_tier_pricing, get_sorted_tiers
from groupbuy.models import GroupBuyCampaign
from orders.models import Order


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
    categories = Category.objects.order_by("code", "name")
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
    attach_vendor_ratings({c["product"].vendor for c in product_cards})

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
    vendor_reviews = product.vendor.reviews.select_related("buyer", "order")[:3]

    return render(
        request,
        "catalog/product_detail.html",
        {
            "product": product,
            "tiers": tiers,
            "initial_pricing": initial_pricing,
            "open_campaigns": open_campaigns,
            "vendor_summary": product.vendor.rating_summary,
            "vendor_reviews": vendor_reviews,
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

    from django.conf import settings
    from django.urls import reverse
    from accounts.email_backend import get_active_gmail_credential

    gmail_refresh_token, gmail_sender_email = get_active_gmail_credential()
    gmail_callback_uri = request.build_absolute_uri(reverse("accounts:gmail_oauth_callback"))

    return render(
        request,
        "catalog/admin_moderation.html",
        {
            "vendors": vendors,
            "categories": categories,
            "cat_form": cat_form,
            "gmail_configured": bool(settings.GMAIL_CLIENT_ID and settings.GMAIL_CLIENT_SECRET),
            "gmail_connected": bool(gmail_refresh_token),
            "gmail_sender_email": gmail_sender_email,
            "gmail_callback_uri": gmail_callback_uri,
        },
    )


def vendor_ranking_view(request):
    """Bảng xếp hạng uy tín & đánh giá các gian hàng nhà sản xuất."""
    sort_by = (request.GET.get("sap_xep") or "rating").strip()
    qs = Vendor.objects.filter(is_approved=True).annotate(
        avg_rating=Coalesce(Avg("reviews__rating"), Value(0.0), output_field=FloatField()),
        avg_delivery=Coalesce(Avg("reviews__delivery_rating"), Value(0.0), output_field=FloatField()),
        avg_quality=Coalesce(Avg("reviews__quality_rating"), Value(0.0), output_field=FloatField()),
        review_count=Count("reviews", distinct=True),
        completed_orders_count=Count(
            "orders",
            filter=Q(orders__order_status=Order.STATUS_COMPLETED),
            distinct=True,
        ),
        active_products_count=Count(
            "products",
            filter=Q(products__is_active=True),
            distinct=True,
        ),
    )

    if sort_by == "reviews":
        qs = qs.order_by("-review_count", "-avg_rating", "-completed_orders_count", "name")
    elif sort_by == "orders":
        qs = qs.order_by("-completed_orders_count", "-avg_rating", "-review_count", "name")
    else:
        sort_by = "rating"
        qs = qs.order_by("-avg_rating", "-review_count", "-completed_orders_count", "name")

    ranked_vendors = []
    for idx, v in enumerate(qs, start=1):
        ranked_vendors.append(
            {
                "rank": idx,
                "vendor": v,
                "avg_rating": round(float(v.avg_rating or 0.0), 1),
                "avg_delivery": round(float(v.avg_delivery or 0.0), 1),
                "avg_quality": round(float(v.avg_quality or 0.0), 1),
                "review_count": int(v.review_count or 0),
                "completed_orders_count": int(v.completed_orders_count or 0),
                "active_products_count": int(v.active_products_count or 0),
            }
        )

    return render(
        request,
        "catalog/vendor_ranking.html",
        {
            "ranked_vendors": ranked_vendors,
            "sort_by": sort_by,
        },
    )


def vendor_detail_view(request, slug: str):
    """Trang hồ sơ gian hàng, điểm uy tín và toàn bộ đánh giá thực tế."""
    vendor = get_object_or_404(Vendor.objects.select_related("owner"), slug=slug)
    is_owner = (
        request.user.is_authenticated
        and hasattr(request.user, "vendor")
        and request.user.vendor.id == vendor.id
    )
    if not vendor.is_approved and not is_owner and not (request.user.is_authenticated and request.user.is_platform_admin):
        raise Http404("Gian hàng chưa được duyệt.")

    if request.method == "POST":
        if not request.user.is_authenticated or (not is_owner and not request.user.is_platform_admin):
            raise PermissionDenied("Chỉ chủ gian hàng này mới được phản hồi đánh giá.")
        review = get_object_or_404(VendorReview, pk=request.POST.get("review_id"), vendor=vendor)
        reply_form = SellerReplyForm(request.POST)
        if reply_form.is_valid():
            review.seller_reply = reply_form.cleaned_data["seller_reply"].strip()
            review.replied_at = timezone.now()
            review.save(update_fields=["seller_reply", "replied_at", "updated_at"])
            messages.success(request, f"Đã gửi phản hồi cho đánh giá đơn {review.order.order_code}.")
            return redirect("catalog:vendor_detail", slug=vendor.slug)

    reviews = list(vendor.reviews.select_related("buyer", "order").order_by("-created_at", "-id"))
    star_counts = {star: 0 for star in range(5, 0, -1)}
    for rev in reviews:
        if rev.rating in star_counts:
            star_counts[rev.rating] += 1
    total_reviews = len(reviews)
    star_breakdown = [
        {
            "star": star,
            "count": star_counts[star],
            "percent": round(star_counts[star] * 100 / total_reviews) if total_reviews else 0,
        }
        for star in range(5, 0, -1)
    ]

    products = list(
        vendor.products.filter(is_active=True)
        .select_related("category")
        .prefetch_related("price_tiers")
        .order_by("category__code", "name")
    )
    product_cards = []
    for p in products:
        tiers = get_sorted_tiers(p)
        product_cards.append(
            {
                "product": p,
                "tiers": tiers,
                "min_price": min(t["unit_price"] for t in tiers),
                "max_price": max(t["unit_price"] for t in tiers),
            }
        )

    return render(
        request,
        "catalog/vendor_detail.html",
        {
            "vendor": vendor,
            "summary": vendor.rating_summary,
            "reviews": reviews,
            "star_breakdown": star_breakdown,
            "product_cards": product_cards,
            "is_owner": is_owner,
            "reply_form": SellerReplyForm(),
        },
    )


@login_required
@require_POST
def submit_vendor_review_view(request, order_code: str):
    """Người mua đánh giá nhà bán sau khi đơn hàng đã hoàn tất."""
    order = get_object_or_404(Order.objects.select_related("vendor", "buyer"), order_code=order_code)
    if order.buyer_id != request.user.id:
        raise PermissionDenied("Bạn chỉ được đánh giá đơn hàng của chính mình.")
    if order.order_status != Order.STATUS_COMPLETED:
        messages.error(request, "Chỉ có thể đánh giá nhà bán sau khi đơn hàng ở trạng thái Hoàn tất.")
        return redirect("orders:order_detail", order_code=order.order_code)

    existing_review = getattr(order, "review", None)
    form = VendorReviewForm(request.POST, instance=existing_review)
    if form.is_valid():
        review = form.save(commit=False)
        review.vendor = order.vendor
        review.order = order
        review.buyer = request.user
        review.save()
        if existing_review:
            messages.success(request, f"Đã cập nhật đánh giá của bạn cho gian hàng {order.vendor.name}.")
        else:
            messages.success(request, f"Cảm ơn bạn đã đánh giá {review.rating}★ cho gian hàng {order.vendor.name}.")
    else:
        messages.error(request, "Vui lòng chọn điểm đánh giá hợp lệ từ 1 đến 5 sao.")
    return redirect("orders:order_detail", order_code=order.order_code)
