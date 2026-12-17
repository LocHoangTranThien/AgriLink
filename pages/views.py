from django.db.models import Count, Q
from django.utils import timezone
from django.contrib import messages
from django.shortcuts import redirect, render

from catalog.models import Category, Product, Vendor, attach_vendor_ratings
from catalog.pricing import get_sorted_tiers
from groupbuy.models import GroupBuyCampaign
from orders.forms import ComplaintForm
from orders.models import Complaint, Order


def home_view(request):
    active_products = list(
        Product.objects.filter(is_active=True, vendor__is_approved=True)
        .select_related("vendor", "category")
        .prefetch_related("price_tiers")
        .order_by("category__code", "id")
    )
    # Pick diverse featured items across categories (up to 8)
    selected = []
    seen_cats = set()
    for p in active_products:
        if p.category_id not in seen_cats:
            selected.append(p)
            seen_cats.add(p.category_id)
            if len(selected) >= 8:
                break
    if len(selected) < 8:
        selected_ids = {p.id for p in selected}
        for p in active_products:
            if p.id not in selected_ids:
                selected.append(p)
                if len(selected) >= 8:
                    break

    featured_cards = []
    for p in selected:
        tiers = get_sorted_tiers(p)
        featured_cards.append(
            {
                "product": p,
                "tiers": tiers,
                "min_price": min(t["unit_price"] for t in tiers),
                "max_price": max(t["unit_price"] for t in tiers),
            }
        )
    attach_vendor_ratings({c["product"].vendor for c in featured_cards})

    open_campaigns = GroupBuyCampaign.objects.filter(
        status__in=[GroupBuyCampaign.STATUS_OPEN, GroupBuyCampaign.STATUS_CONFIRMING],
        deadline__gte=timezone.now(),
    ).select_related("vendor", "product")[:3]
    categories = (
        Category.objects.annotate(
            active_count=Count(
                "products",
                filter=Q(products__is_active=True, products__vendor__is_approved=True),
            )
        )
        .filter(active_count__gt=0)
        .order_by("code", "name")
    )

    return render(
        request,
        "pages/home.html",
        {
            "featured_cards": featured_cards,
            "open_campaigns": open_campaigns,
            "categories": categories,
            "total_products": len(active_products),
            "total_vendors": Vendor.objects.filter(is_approved=True).count(),
            "total_categories": categories.count(),
        },
    )


def guide_group_buy_view(request):
    """Trang hướng dẫn mua chung HTX chuẩn SEO (M12), dẫn thẳng tới các đợt gom đang mở."""
    open_campaigns = GroupBuyCampaign.objects.filter(
        status__in=[GroupBuyCampaign.STATUS_OPEN, GroupBuyCampaign.STATUS_CONFIRMING], deadline__gte=timezone.now(),
    ).select_related("vendor", "product")
    return render(
        request,
        "pages/guide_group_buy.html",
        {"open_campaigns": open_campaigns},
    )


def policies_view(request):
    """Trang 4 nhóm chính sách minh bạch (Slide 28 Ch3) và tiếp nhận khiếu nại theo mã đơn (M14)."""
    if request.method == "POST":
        form = ComplaintForm(request.POST)
        if form.is_valid():
            complaint = form.save(commit=False)
            if request.user.is_authenticated:
                complaint.reporter = request.user
            order = Order.objects.filter(order_code__iexact=complaint.order_code.strip()).first()
            if order:
                complaint.order = order
                complaint.order_code = order.order_code
            complaint.save()
            messages.success(
                request,
                f"Đã tiếp nhận khiếu nại cho mã đơn {complaint.order_code}. Bộ phận điều phối sẽ đối chiếu biên nhận trong 24 giờ.",
            )
            return redirect("pages:policies")
    else:
        initial = {}
        if request.GET.get("order_code"):
            initial["order_code"] = request.GET.get("order_code")
        if request.user.is_authenticated:
            initial["reporter_name"] = request.user.get_full_name().strip() or request.user.username
            initial["reporter_phone"] = request.user.phone
        form = ComplaintForm(initial=initial)

    recent_complaints = []
    if request.user.is_authenticated:
        if request.user.is_platform_admin:
            recent_complaints = Complaint.objects.all()[:10]
        else:
            recent_complaints = Complaint.objects.filter(reporter=request.user)[:10]

    return render(
        request,
        "pages/policies.html",
        {
            "form": form,
            "recent_complaints": recent_complaints,
        },
    )
