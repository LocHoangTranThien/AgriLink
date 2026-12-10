from decimal import Decimal
import uuid
from django.db import IntegrityError, transaction
from django.utils import timezone

from catalog.models import Product
from catalog.pricing import calculate_tier_pricing
from orders.models import Cart, Coupon, Order, OrderItem, PaymentTransaction


class CheckoutError(Exception):
    """Lỗi nghiệp vụ khi kiểm tra tồn kho hoặc tạo đơn hàng."""


def generate_order_code() -> str:
    stamp = timezone.localtime().strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:6].upper()
    return f"AGL-{stamp}-{suffix}"


def _resolve_coupon(coupon_code: str, total_subtotal: int) -> tuple[Coupon | None, int]:
    code = (coupon_code or "").strip().upper()
    if not code:
        return None, 0
    try:
        coupon = Coupon.objects.get(code__iexact=code, is_active=True)
    except Coupon.DoesNotExist as exc:
        raise CheckoutError(f"Mã giảm giá '{code}' không tồn tại hoặc đã ngừng áp dụng.") from exc
    discount = coupon.calculate_discount(total_subtotal)
    if discount <= 0:
        min_fmt = f"{coupon.min_order_amount:,}".replace(",", ".")
        raise CheckoutError(
            f"Mã '{coupon.code}' yêu cầu tổng tiền hàng tối thiểu {min_fmt}đ."
        )
    return coupon, discount


@transaction.atomic
def checkout_cart(
    *,
    user,
    receiver_name: str,
    receiver_phone: str,
    delivery_address: str,
    delivery_mode: str = Order.DELIVERY_DOOR,
    payment_method: str = Order.PAYMENT_COD,
    coupon_code: str = "",
    idempotency_key: str | None = None,
    note: str = "",
) -> tuple[list[Order], bool]:
    """
    Tách giỏ hàng theo từng nhà bán, khóa dòng tồn kho bằng select_for_update(),
    lưu đơn giá snapshot tại thời điểm chốt và chống bấm đặt lặp qua idempotency_key.
    Trả về (danh_sach_don, la_don_moi).
    """
    if idempotency_key:
        existing = list(
            Order.objects.filter(buyer=user, idempotency_key=idempotency_key).order_by("id")
        )
        if existing:
            return existing, False

    cart = Cart.objects.filter(user=user).first()
    if not cart:
        raise CheckoutError("Giỏ hàng của bạn đang trống.")

    cart_items = list(
        cart.items.select_related("product", "product__vendor").order_by("product_id")
    )
    if not cart_items:
        raise CheckoutError("Giỏ hàng của bạn đang trống.")

    product_ids = [item.product_id for item in cart_items]
    locked_products = {
        p.id: p
        for p in Product.objects.select_for_update()
        .select_related("vendor")
        .filter(id__in=product_ids)
        .order_by("id")
    }

    for item in cart_items:
        product = locked_products[item.product_id]
        if not product.is_active or not product.vendor.is_approved:
            raise CheckoutError(f"Sản phẩm '{product.name}' hiện ngừng kinh doanh.")
        if item.quantity > product.stock:
            raise CheckoutError(
                f"Sản phẩm '{product.name}' chỉ còn {product.stock} bao trong kho "
                f"(bạn đang đặt {item.quantity} bao)."
            )

    vendor_groups: dict[int, list] = {}
    overall_subtotal = 0
    computed_lines: list[tuple] = []

    for item in cart_items:
        product = locked_products[item.product_id]
        pricing = calculate_tier_pricing(product, item.quantity)
        overall_subtotal += pricing["subtotal"]
        computed_lines.append((item, product, pricing))
        vendor_groups.setdefault(product.vendor_id, []).append((item, product, pricing))

    coupon, total_discount = _resolve_coupon(coupon_code, overall_subtotal)

    created_orders: list[Order] = []
    remaining_discount = total_discount
    vendor_ids = sorted(vendor_groups.keys())

    for idx, vendor_id in enumerate(vendor_ids):
        lines = vendor_groups[vendor_id]
        vendor = lines[0][1].vendor
        vendor_subtotal = sum(p["subtotal"] for _, _, p in lines)

        if delivery_mode == Order.DELIVERY_HTX:
            shipping_fee = 15000
        else:
            shipping_fee = max(prod.shipping_fee_per_order for _, prod, _ in lines)

        if idx == len(vendor_ids) - 1:
            order_discount = min(remaining_discount, vendor_subtotal)
        else:
            share = round(total_discount * vendor_subtotal / overall_subtotal) if overall_subtotal else 0
            order_discount = min(share, remaining_discount, vendor_subtotal)
        remaining_discount -= order_discount

        total_amount = max(0, vendor_subtotal + shipping_fee - order_discount)
        payment_status = (
            Order.PAY_UNPAID
            if payment_method == Order.PAYMENT_COD
            else Order.PAY_PENDING_VERIFY
        )
        commission_rate = Decimal("3.00")
        commission_amount = round(vendor_subtotal * float(commission_rate) / 100)

        order = Order.objects.create(
            order_code=generate_order_code(),
            buyer=user,
            vendor=vendor,
            source_type=Order.SOURCE_DIRECT,
            delivery_mode=delivery_mode,
            delivery_address=delivery_address.strip(),
            receiver_name=receiver_name.strip(),
            receiver_phone=receiver_phone.strip(),
            payment_method=payment_method,
            order_status=Order.STATUS_PENDING,
            payment_status=payment_status,
            subtotal_amount=vendor_subtotal,
            shipping_fee=shipping_fee,
            discount_amount=order_discount,
            coupon_code=coupon.code if coupon and order_discount > 0 else "",
            total_amount=total_amount,
            commission_rate=commission_rate,
            commission_amount=commission_amount,
            idempotency_key=idempotency_key or None,
            note=note.strip(),
        )

        for item, product, pricing in lines:
            OrderItem.objects.create(
                order=order,
                product=product,
                product_name_snapshot=product.name,
                sku_snapshot=product.sku,
                quantity=item.quantity,
                unit_price=pricing["unit_price"],
                line_total=pricing["subtotal"],
            )
            product.stock -= item.quantity
            product.save(update_fields=["stock"])

        created_orders.append(order)

    cart.items.all().delete()
    return created_orders, True


@transaction.atomic
def reconcile_simulated_payment(
    *,
    order: Order,
    reference_code: str,
    received_amount: int,
    callback_event_id: str,
    note: str = "",
) -> tuple[PaymentTransaction, bool]:
    """
    Đối soát giao dịch chuyển khoản thử nghiệm theo mã tham chiếu và số tiền.
    Hỗ trợ chống thông báo lặp thông qua callback_event_id duy nhất.
    Trả về (transaction_record, is_duplicate_ignored).
    """
    existing = PaymentTransaction.objects.filter(callback_event_id=callback_event_id).first()
    if existing:
        return existing, True

    locked_order = Order.objects.select_for_update().get(pk=order.pk)
    ref_clean = (reference_code or "").strip().upper()
    code_matches = ref_clean == locked_order.order_code.upper()
    amount_matches = int(received_amount) == int(locked_order.total_amount)

    if code_matches and amount_matches:
        result = PaymentTransaction.RESULT_MATCHED
        locked_order.payment_status = Order.PAY_PAID
        locked_order.save(update_fields=["payment_status", "updated_at"])
        default_note = "Khớp mã tham chiếu và số tiền. Đã ghi nhận thanh toán."
    else:
        result = PaymentTransaction.RESULT_MISMATCHED
        locked_order.payment_status = Order.PAY_MISMATCHED
        locked_order.save(update_fields=["payment_status", "updated_at"])
        exp_fmt = f"{locked_order.total_amount:,}".replace(",", ".")
        rec_fmt = f"{int(received_amount):,}".replace(",", ".")
        default_note = (
            f"Sai lệch đối soát (kỳ vọng {exp_fmt}đ với mã "
            f"{locked_order.order_code}; nhận {rec_fmt}đ với mã {ref_clean}). "
            f"Giữ trạng thái chờ kiểm tra."
        )

    try:
        tx = PaymentTransaction.objects.create(
            order=locked_order,
            reference_code=ref_clean or "KHONG-MA",
            callback_event_id=callback_event_id,
            expected_amount=locked_order.total_amount,
            received_amount=int(received_amount),
            result=result,
            note=note.strip() or default_note,
        )
    except IntegrityError:
        existing = PaymentTransaction.objects.get(callback_event_id=callback_event_id)
        return existing, True

    return tx, False
