from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from catalog.models import Product
from groupbuy.models import GroupBuyCampaign, GroupBuyParticipation
from orders.models import Order, OrderItem
from orders.services import generate_order_code


class GroupBuyError(Exception):
    """Lỗi nghiệp vụ trong quá trình đăng ký, xác nhận hoặc chốt đợt gom."""


@transaction.atomic
def register_or_update_participation(*, campaign: GroupBuyCampaign, buyer, quantity: int) -> tuple[GroupBuyParticipation, bool]:
    """
    Đăng ký hoặc cập nhật số bao của một hộ trong đợt gom.
    Dùng UniqueConstraint(campaign, buyer) để sửa 3 -> 5 bao ghi đúng 5 bao.
    Nếu đạt ngưỡng tối thiểu thì mở bước xác nhận cho toàn bộ hộ đã tham gia.
    """
    if quantity < 1:
        raise GroupBuyError("Số bao đăng ký phải từ 1 bao trở lên.")

    locked_campaign = GroupBuyCampaign.objects.select_for_update().get(pk=campaign.pk)
    if locked_campaign.is_closed:
        raise GroupBuyError("Đợt gom đơn này đã chốt hoặc hết hạn.")
    if locked_campaign.is_expired_by_time:
        raise GroupBuyError("Đợt gom đơn đã quá hạn đăng ký.")

    participation, created = GroupBuyParticipation.objects.get_or_create(
        campaign=locked_campaign,
        buyer=buyer,
        defaults={"registered_qty": quantity},
    )
    if not created:
        participation.registered_qty = quantity
        if participation.is_confirmed:
            participation.is_confirmed = False
            participation.confirmed_qty = 0
            participation.confirmed_at = None
        participation.save()

    if (
        locked_campaign.status == GroupBuyCampaign.STATUS_OPEN
        and locked_campaign.registered_qty >= locked_campaign.min_threshold_qty
    ):
        locked_campaign.status = GroupBuyCampaign.STATUS_CONFIRMING
        locked_campaign.save(update_fields=["status"])

    return participation, created


@transaction.atomic
def confirm_participation(*, campaign: GroupBuyCampaign, buyer) -> tuple[GroupBuyParticipation, bool]:
    """
    Xác nhận tham gia khi đợt gom đã đạt ngưỡng mở xác nhận.
    Chống xác nhận lặp: trả về (participation, False) nếu đã xác nhận trước đó.
    """
    locked_campaign = GroupBuyCampaign.objects.select_for_update().get(pk=campaign.pk)
    if locked_campaign.is_closed:
        raise GroupBuyError("Đợt gom đã đóng, không thể xác nhận thêm.")
    if locked_campaign.status != GroupBuyCampaign.STATUS_CONFIRMING:
        raise GroupBuyError(
            f"Đợt gom chưa đạt ngưỡng tối thiểu {locked_campaign.min_threshold_qty} bao "
            f"(hiện đăng ký {locked_campaign.registered_qty} bao)."
        )

    participation = (
        GroupBuyParticipation.objects.select_for_update()
        .filter(campaign=locked_campaign, buyer=buyer)
        .first()
    )
    if not participation:
        raise GroupBuyError("Bạn chưa đăng ký số bao trong đợt gom này.")

    if participation.is_confirmed:
        return participation, False

    participation.is_confirmed = True
    participation.confirmed_qty = participation.registered_qty
    participation.confirmed_at = timezone.now()
    participation.save(update_fields=["is_confirmed", "confirmed_qty", "confirmed_at", "updated_at"])
    return participation, True


@transaction.atomic
def close_campaign(*, campaign: GroupBuyCampaign, force_expire: bool = False) -> dict:
    """
    Chốt đợt gom HTX:
    - Nếu đã đóng trước đó: không tạo lại đơn hoặc trừ tồn kho (idempotent).
    - Nếu hết hạn mà chưa đủ ngưỡng xác nhận (ví dụ 90/100): chuyển closed_expired, không tạo đơn hay khoản thu.
    - Nếu đủ số bao xác nhận và đủ tồn kho: tạo đơn tập trung tại HTX cho từng hộ đã xác nhận.
    """
    locked_campaign = (
        GroupBuyCampaign.objects.select_for_update()
        .select_related("product", "vendor")
        .get(pk=campaign.pk)
    )

    if locked_campaign.is_closed:
        return {
            "status": locked_campaign.status,
            "orders_created": 0,
            "orders": [],
            "idempotent": True,
        }

    confirmed_total = locked_campaign.confirmed_qty
    is_past_deadline = timezone.now() >= locked_campaign.deadline

    if force_expire or (is_past_deadline and confirmed_total < locked_campaign.min_threshold_qty):
        locked_campaign.status = GroupBuyCampaign.STATUS_CLOSED_EXPIRED
        locked_campaign.closed_at = timezone.now()
        locked_campaign.save(update_fields=["status", "closed_at"])
        return {
            "status": locked_campaign.status,
            "orders_created": 0,
            "orders": [],
            "idempotent": False,
        }

    if confirmed_total < locked_campaign.min_threshold_qty:
        raise GroupBuyError(
            f"Số bao đã xác nhận ({confirmed_total}) chưa đạt ngưỡng tối thiểu "
            f"{locked_campaign.min_threshold_qty} bao."
        )

    locked_product = Product.objects.select_for_update().get(pk=locked_campaign.product_id)
    if locked_product.stock < confirmed_total:
        raise GroupBuyError(
            f"Tồn kho sản phẩm '{locked_product.name}' hiện chỉ còn {locked_product.stock} bao, "
            f"không đủ để chốt {confirmed_total} bao đã xác nhận."
        )

    confirmed_participations = list(
        locked_campaign.participations.select_for_update()
        .select_related("buyer")
        .filter(is_confirmed=True, order__isnull=True)
        .order_by("id")
    )

    created_orders: list[Order] = []
    commission_rate = Decimal("3.00")

    for part in confirmed_participations:
        qty = part.confirmed_qty
        subtotal = locked_campaign.group_unit_price * qty
        shipping_fee = locked_campaign.shipping_fee_per_household
        total_amount = subtotal + shipping_fee
        commission_amount = round(subtotal * float(commission_rate) / 100)

        order = Order.objects.create(
            order_code=generate_order_code(),
            buyer=part.buyer,
            vendor=locked_campaign.vendor,
            source_type=Order.SOURCE_GROUP_BUY,
            group_buy=locked_campaign,
            delivery_mode=Order.DELIVERY_HTX,
            delivery_address=locked_campaign.pickup_point,
            receiver_name=part.buyer.get_full_name().strip() or part.buyer.username,
            receiver_phone=part.buyer.phone or "0900000000",
            payment_method=Order.PAYMENT_COD,
            order_status=Order.STATUS_CONFIRMED,
            payment_status=Order.PAY_UNPAID,
            subtotal_amount=subtotal,
            shipping_fee=shipping_fee,
            discount_amount=0,
            total_amount=total_amount,
            commission_rate=commission_rate,
            commission_amount=commission_amount,
            note=f"Đơn tự động từ đợt gom {locked_campaign.code} - Nhận tại {locked_campaign.pickup_point}",
        )
        OrderItem.objects.create(
            order=order,
            product=locked_product,
            product_name_snapshot=locked_product.name,
            sku_snapshot=locked_product.sku,
            quantity=qty,
            unit_price=locked_campaign.group_unit_price,
            line_total=subtotal,
        )
        part.order = order
        part.save(update_fields=["order"])
        created_orders.append(order)

    locked_product.stock -= confirmed_total
    locked_product.save(update_fields=["stock"])

    locked_campaign.status = GroupBuyCampaign.STATUS_CLOSED_SUCCESS
    locked_campaign.closed_at = timezone.now()
    locked_campaign.save(update_fields=["status", "closed_at"])

    return {
        "status": locked_campaign.status,
        "orders_created": len(created_orders),
        "orders": created_orders,
        "idempotent": False,
    }
