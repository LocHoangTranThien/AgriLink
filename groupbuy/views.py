from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import seller_required
from groupbuy.forms import GroupBuyCampaignForm
from groupbuy.models import GroupBuyCampaign, GroupBuyParticipation
from groupbuy.services import (
    GroupBuyError,
    close_campaign,
    confirm_participation,
    register_or_update_participation,
)


def campaign_list_view(request):
    campaigns = GroupBuyCampaign.objects.select_related("vendor", "product").prefetch_related("participations")
    return render(request, "groupbuy/campaign_list.html", {"campaigns": campaigns})


def campaign_detail_view(request, slug: str):
    campaign = get_object_or_404(
        GroupBuyCampaign.objects.select_related("vendor", "product").prefetch_related("participations__buyer"),
        slug=slug,
    )
    my_participation = None
    if request.user.is_authenticated:
        my_participation = GroupBuyParticipation.objects.filter(
            campaign=campaign,
            buyer=request.user,
        ).first()

    is_owner_seller = (
        request.user.is_authenticated
        and hasattr(request.user, "vendor")
        and request.user.vendor.id == campaign.vendor_id
    )

    return render(
        request,
        "groupbuy/campaign_detail.html",
        {
            "campaign": campaign,
            "my_participation": my_participation,
            "participations": campaign.participations.select_related("buyer", "order").order_by("-updated_at"),
            "is_owner_seller": is_owner_seller,
        },
    )


@seller_required
def campaign_create_view(request):
    vendor = getattr(request.user, "vendor", None)
    if not vendor:
        raise PermissionDenied("Tài khoản chưa có gian hàng.")
    if request.method == "POST":
        form = GroupBuyCampaignForm(request.POST, vendor=vendor)
        if form.is_valid():
            campaign = form.save(vendor=vendor)
            messages.success(request, f"Đã mở đợt gom HTX '{campaign.title}' ({campaign.code}).")
            return redirect("groupbuy:campaign_detail", slug=campaign.slug)
    else:
        form = GroupBuyCampaignForm(vendor=vendor)
    return render(request, "groupbuy/campaign_form.html", {"form": form, "vendor": vendor})


@login_required
@require_POST
def participate_view(request, slug: str):
    campaign = get_object_or_404(GroupBuyCampaign, slug=slug)
    try:
        qty = int(request.POST.get("quantity", 1))
    except ValueError:
        qty = 1

    try:
        participation, created = register_or_update_participation(
            campaign=campaign,
            buyer=request.user,
            quantity=qty,
        )
        campaign.refresh_from_db()
        if created:
            msg = f"Đã đăng ký {participation.registered_qty} bao vào đợt gom {campaign.code}."
        else:
            msg = f"Đã cập nhật số đăng ký của bạn thành {participation.registered_qty} bao."
        if campaign.status == GroupBuyCampaign.STATUS_CONFIRMING:
            msg += f" Đợt gom đã đạt {campaign.registered_qty}/{campaign.min_threshold_qty} bao và mở bước xác nhận!"
        messages.success(request, msg)
    except GroupBuyError as exc:
        messages.error(request, str(exc))

    return redirect("groupbuy:campaign_detail", slug=campaign.slug)


@login_required
@require_POST
def confirm_view(request, slug: str):
    campaign = get_object_or_404(GroupBuyCampaign, slug=slug)
    try:
        participation, changed = confirm_participation(campaign=campaign, buyer=request.user)
        if changed:
            messages.success(
                request,
                f"Đã xác nhận chốt {participation.confirmed_qty} bao trong đợt gom {campaign.code}.",
            )
        else:
            messages.info(
                request,
                f"Bạn đã xác nhận {participation.confirmed_qty} bao trước đó (không cộng trùng hai lần).",
            )
    except GroupBuyError as exc:
        messages.error(request, str(exc))

    return redirect("groupbuy:campaign_detail", slug=campaign.slug)


@login_required
@require_POST
def close_campaign_view(request, slug: str):
    campaign = get_object_or_404(GroupBuyCampaign, slug=slug)
    vendor = getattr(request.user, "vendor", None)
    if not request.user.is_platform_admin and (not vendor or campaign.vendor_id != vendor.id):
        raise PermissionDenied("Chỉ nhà bán chủ đợt gom hoặc quản trị viên mới được chốt đợt.")

    force_expire = request.POST.get("action") == "expire"
    try:
        res = close_campaign(campaign=campaign, force_expire=force_expire)
        if res["idempotent"]:
            messages.info(request, "Đợt gom này đã được chốt trước đó (không tạo lặp đơn hàng).")
        elif res["status"] == GroupBuyCampaign.STATUS_CLOSED_EXPIRED:
            messages.warning(
                request,
                "Đợt gom hết hạn khi chưa đạt ngưỡng xác nhận. Đã đóng đợt và KHÔNG tạo đơn hay khoản thu nào.",
            )
        else:
            messages.success(
                request,
                f"Đã chốt đợt gom thành công! Tự động tạo {res['orders_created']} đơn giao tập trung tại HTX.",
            )
    except GroupBuyError as exc:
        messages.error(request, str(exc))

    return redirect("groupbuy:campaign_detail", slug=campaign.slug)
