import uuid
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import admin_required, seller_required
from catalog.models import Product, Vendor
from catalog.pricing import calculate_tier_pricing, get_sorted_tiers
from orders.forms import CheckoutForm, RFQCreateForm
from orders.models import Cart, CartItem, Complaint, Coupon, Order, OrderItem, PaymentTransaction, RFQRequest
from orders.services import (
    CheckoutError,
    checkout_cart,
    generate_order_code,
    reconcile_simulated_payment,
)


def _get_or_create_cart(user) -> Cart:
    cart, _ = Cart.objects.get_or_create(user=user)
    return cart


def _can_view_order(user, order: Order) -> bool:
    if user.is_platform_admin:
        return True
    if order.buyer_id == user.id:
        return True
    vendor = getattr(user, "vendor", None)
    if vendor and order.vendor_id == vendor.id:
        return True
    return False


@login_required
def cart_detail_view(request):
    cart = _get_or_create_cart(request.user)
    items = list(cart.items.select_related("product", "product__vendor").order_by("product__vendor_id", "id"))

    line_rows = []
    grand_subtotal = 0
    vendor_set = set()

    for item in items:
        pricing = calculate_tier_pricing(item.product, item.quantity)
        tiers = get_sorted_tiers(item.product)
        grand_subtotal += pricing["subtotal"]
        vendor_set.add(item.product.vendor_id)
        line_rows.append(
            {
                "item": item,
                "pricing": pricing,
                "tiers": tiers,
                "script_id": f"tiers-item-{item.id}",
            }
        )

    return render(
        request,
        "orders/cart.html",
        {
            "line_rows": line_rows,
            "grand_subtotal": grand_subtotal,
            "vendor_count": len(vendor_set),
        },
    )


@login_required
@require_POST
def cart_add_view(request, product_id: int):
    product = get_object_or_404(Product, pk=product_id, is_active=True, vendor__is_approved=True)
    try:
        qty = max(1, int(request.POST.get("quantity", 1)))
    except ValueError:
        qty = 1

    cart = _get_or_create_cart(request.user)
    item = CartItem.objects.filter(cart=cart, product=product).first()
    new_qty = (item.quantity + qty) if item else qty

    if new_qty > product.stock:
        messages.warning(
            request,
            f"Sản phẩm '{product.name}' hiện chỉ còn {product.stock} bao trong kho.",
        )
        new_qty = min(new_qty, max(1, product.stock))

    if product.stock <= 0:
        messages.error(request, f"Sản phẩm '{product.name}' đã hết hàng.")
        return redirect("catalog:product_detail", slug=product.slug)

    if item:
        item.quantity = new_qty
        item.save(update_fields=["quantity"])
    else:
        CartItem.objects.create(cart=cart, product=product, quantity=new_qty)

    messages.success(request, f"Đã thêm {qty} bao '{product.name}' vào giỏ hàng.")
    return redirect("orders:cart_detail")


@login_required
@require_POST
def cart_update_view(request, item_id: int):
    cart = _get_or_create_cart(request.user)
    item = get_object_or_404(CartItem, pk=item_id, cart=cart)
    try:
        qty = int(request.POST.get("quantity", 1))
    except ValueError:
        qty = 1

    if qty <= 0:
        item.delete()
        messages.info(request, "Đã xóa dòng hàng khỏi giỏ.")
    else:
        item.quantity = qty
        item.save(update_fields=["quantity"])
        messages.success(request, f"Đã cập nhật số lượng '{item.product.name}' thành {qty} bao.")
    return redirect("orders:cart_detail")


@login_required
@require_POST
def cart_remove_view(request, item_id: int):
    cart = _get_or_create_cart(request.user)
    item = get_object_or_404(CartItem, pk=item_id, cart=cart)
    item.delete()
    messages.info(request, "Đã xóa sản phẩm khỏi giỏ hàng.")
    return redirect("orders:cart_detail")


@login_required
def checkout_view(request):
    cart = _get_or_create_cart(request.user)
    items = list(cart.items.select_related("product", "product__vendor").order_by("product__vendor_id", "id"))
    if not items:
        messages.info(request, "Giỏ hàng đang trống. Vui lòng chọn sản phẩm trước khi thanh toán.")
        return redirect("catalog:product_list")

    vendor_previews = {}
    overall_subtotal = 0
    for item in items:
        pricing = calculate_tier_pricing(item.product, item.quantity)
        overall_subtotal += pricing["subtotal"]
        v = item.product.vendor
        if v.id not in vendor_previews:
            vendor_previews[v.id] = {
                "vendor": v,
                "lines": [],
                "subtotal": 0,
                "door_shipping": 0,
            }
        vendor_previews[v.id]["lines"].append((item, pricing))
        vendor_previews[v.id]["subtotal"] += pricing["subtotal"]
        vendor_previews[v.id]["door_shipping"] = max(
            vendor_previews[v.id]["door_shipping"],
            item.product.shipping_fee_per_order,
        )

    total_door_shipping = sum(vp["door_shipping"] for vp in vendor_previews.values())
    total_htx_shipping = 15000 * len(vendor_previews)

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid() and "preview" not in request.POST:
            try:
                orders, is_new = checkout_cart(
                    user=request.user,
                    receiver_name=form.cleaned_data["receiver_name"],
                    receiver_phone=form.cleaned_data["receiver_phone"],
                    delivery_address=form.cleaned_data["delivery_address"],
                    delivery_mode=form.cleaned_data["delivery_mode"],
                    payment_method=form.cleaned_data["payment_method"],
                    coupon_code=form.cleaned_data.get("coupon_code", ""),
                    idempotency_key=form.cleaned_data["idempotency_key"],
                    note=form.cleaned_data.get("note", ""),
                )
                codes = ", ".join(o.order_code for o in orders)
                if is_new:
                    messages.success(
                        request,
                        f"Đặt hàng thành công! Đã tách thành {len(orders)} đơn theo nhà bán: {codes}.",
                    )
                else:
                    messages.info(request, f"Yêu cầu đã được ghi nhận trước đó ({codes}). Không tạo trùng đơn.")
                if len(orders) == 1:
                    return redirect("orders:order_detail", order_code=orders[0].order_code)
                return redirect("orders:order_list")
            except CheckoutError as exc:
                messages.error(request, str(exc))
    else:
        form = CheckoutForm(
            initial={
                "receiver_name": request.user.get_full_name().strip() or request.user.username,
                "receiver_phone": request.user.phone,
                "delivery_address": request.user.address,
                "idempotency_key": uuid.uuid4().hex,
            }
        )

    active_coupons = Coupon.objects.filter(is_active=True)
    discounts = {coupon.code.upper(): coupon.calculate_discount(overall_subtotal) for coupon in active_coupons}
    code = (form["coupon_code"].value() or "").strip().upper()
    selected_discount = discounts.get(code, 0)
    selected_shipping = total_htx_shipping if form["delivery_mode"].value() == Order.DELIVERY_HTX else total_door_shipping
    selected_total = overall_subtotal + selected_shipping - selected_discount
    total_bags = sum(item.quantity for item in items)
    if "preview" in request.POST and code and not selected_discount:
        form.add_error("coupon_code", "Mã không hợp lệ hoặc chưa đủ mức tiền hàng.")

    return render(
        request,
        "orders/checkout.html",
        {
            "form": form,
            "vendor_previews": list(vendor_previews.values()),
            "overall_subtotal": overall_subtotal,
            "total_door_shipping": total_door_shipping,
            "total_htx_shipping": total_htx_shipping,
            "coupon_discounts": discounts,
            "selected_shipping": selected_shipping,
            "selected_total": selected_total,
            "selected_discount": selected_discount,
            "total_bags": total_bags,
            "average_price": round(selected_total / total_bags),
        },
    )


@login_required
def order_list_view(request):
    """Lịch sử đơn hàng của người mua, có tra cứu nhanh theo mã đơn."""
    lookup_code = (request.GET.get("ma_don") or "").strip()
    orders = Order.objects.filter(buyer=request.user).select_related("vendor", "group_buy").prefetch_related("items")
    if lookup_code:
        orders = orders.filter(order_code__icontains=lookup_code)
    return render(
        request,
        "orders/order_list.html",
        {"orders": orders, "lookup_code": lookup_code},
    )


@login_required
def order_detail_view(request, order_code: str):
    order = get_object_or_404(
        Order.objects.select_related("buyer", "vendor", "group_buy").prefetch_related(
            "items", "payment_transactions", "complaints"
        ),
        order_code=order_code,
    )
    if not _can_view_order(request.user, order):
        raise PermissionDenied("Bạn không có quyền xem đơn hàng này.")

    is_order_vendor = hasattr(request.user, "vendor") and request.user.vendor.id == order.vendor_id
    can_change_payment = (
        order.payment_status != Order.PAY_PAID
        and order.order_status in (Order.STATUS_PENDING, Order.STATUS_CONFIRMED)
    )
    existing_review = getattr(order, "review", None)
    can_review = (
        order.buyer_id == request.user.id
        and order.order_status == Order.STATUS_COMPLETED
    )
    from catalog.forms import VendorReviewForm

    review_form = VendorReviewForm(instance=existing_review) if can_review else None
    return render(
        request,
        "orders/order_detail.html",
        {
            "order": order,
            "is_order_vendor": is_order_vendor,
            "can_change_payment": can_change_payment,
            "existing_review": existing_review,
            "can_review": can_review,
            "review_form": review_form,
        },
    )


@login_required
@require_POST
def change_payment_method_view(request, order_code: str):
    """Đổi phương thức thanh toán (COD <-> Chuyển khoản) cho đơn chưa thu tiền và chưa giao."""
    order = get_object_or_404(Order, order_code=order_code)
    if not _can_view_order(request.user, order):
        raise PermissionDenied("Bạn không có quyền thao tác trên đơn hàng này.")

    if order.payment_status == Order.PAY_PAID or order.order_status not in (
        Order.STATUS_PENDING,
        Order.STATUS_CONFIRMED,
    ):
        messages.error(request, "Chỉ có thể đổi phương thức thanh toán khi đơn chưa thu tiền và chưa giao hàng.")
        return redirect("orders:order_detail", order_code=order.order_code)

    new_method = (request.POST.get("payment_method") or "").strip()
    valid_methods = dict(Order.PAYMENT_METHOD_CHOICES)
    if new_method not in valid_methods:
        messages.error(request, "Phương thức thanh toán không hợp lệ.")
        return redirect("orders:order_detail", order_code=order.order_code)

    if new_method != order.payment_method:
        order.payment_method = new_method
        if new_method == Order.PAYMENT_COD:
            order.payment_status = Order.PAY_UNPAID
        else:
            order.payment_status = Order.PAY_PENDING_VERIFY
        order.save(update_fields=["payment_method", "payment_status", "updated_at"])
        messages.success(
            request,
            f"Đã đổi phương thức thanh toán đơn {order.order_code} sang '{valid_methods[new_method]}'.",
        )
    return redirect("orders:order_detail", order_code=order.order_code)


@seller_required
def vendor_orders_view(request):
    """Danh sách đơn hàng của người mua thuộc về gian hàng đang đăng nhập."""
    vendor = getattr(request.user, "vendor", None)
    if not vendor:
        raise PermissionDenied("Tài khoản chưa gắn gian hàng.")
    orders = Order.objects.filter(vendor=vendor).select_related("buyer", "group_buy").prefetch_related("items")
    return render(request, "orders/vendor_orders.html", {"vendor": vendor, "orders": orders})


@admin_required
def admin_orders_view(request):
    """Quản trị viên xem toàn bộ đơn hàng của người mua trên sàn."""
    lookup_code = (request.GET.get("ma_don") or "").strip()
    status_filter = (request.GET.get("trang_thai") or "").strip()
    payment_filter = (request.GET.get("thanh_toan") or "").strip()
    vendor_id = (request.GET.get("gian_hang") or "").strip()

    orders = Order.objects.select_related("buyer", "vendor", "group_buy").prefetch_related("items")
    if lookup_code:
        orders = orders.filter(order_code__icontains=lookup_code)
    if status_filter:
        orders = orders.filter(order_status=status_filter)
    if payment_filter:
        orders = orders.filter(payment_method=payment_filter)
    if vendor_id.isdigit():
        orders = orders.filter(vendor_id=int(vendor_id))

    vendors = Vendor.objects.order_by("name")
    return render(
        request,
        "orders/admin_orders.html",
        {
            "orders": orders,
            "vendors": vendors,
            "lookup_code": lookup_code,
            "status_filter": status_filter,
            "payment_filter": payment_filter,
            "vendor_id": vendor_id,
            "status_choices": Order.ORDER_STATUS_CHOICES,
            "payment_choices": Order.PAYMENT_METHOD_CHOICES,
        },
    )


ALLOWED_ORDER_TRANSITIONS = {
    Order.STATUS_PENDING: {Order.STATUS_CONFIRMED, Order.STATUS_CANCELLED},
    Order.STATUS_CONFIRMED: {Order.STATUS_SHIPPING, Order.STATUS_CANCELLED},
    Order.STATUS_SHIPPING: {Order.STATUS_COMPLETED},
    Order.STATUS_COMPLETED: set(),
    Order.STATUS_CANCELLED: set(),
}


@seller_required
@require_POST
def vendor_order_update_view(request, order_code: str):
    """Nhà bán xử lý đơn theo đúng quy trình: Đặt -> Xác nhận -> Giao hàng -> Hoàn tất."""
    vendor = getattr(request.user, "vendor", None)
    order = get_object_or_404(Order, order_code=order_code)
    if not request.user.is_platform_admin and (not vendor or order.vendor_id != vendor.id):
        raise PermissionDenied("Gian hàng này không có quyền xử lý đơn của gian hàng khác.")

    new_status = (request.POST.get("order_status") or "").strip()
    valid_statuses = dict(Order.ORDER_STATUS_CHOICES)
    if new_status not in valid_statuses:
        messages.error(request, "Trạng thái đơn hàng không hợp lệ.")
        return redirect("orders:order_detail", order_code=order.order_code)

    if new_status != order.order_status:
        allowed_next = ALLOWED_ORDER_TRANSITIONS.get(order.order_status, set())
        if new_status not in allowed_next:
            messages.error(
                request,
                f"Không thể chuyển từ '{order.get_order_status_display()}' sang "
                f"'{valid_statuses[new_status]}'. Vui lòng thực hiện đúng thứ tự: "
                "Đặt hàng → Nhà bán xác nhận → Giao hàng → Hoàn tất.",
            )
            return redirect("orders:order_detail", order_code=order.order_code)

        order.order_status = new_status
        if new_status == Order.STATUS_COMPLETED and order.payment_method == Order.PAYMENT_COD:
            order.payment_status = Order.PAY_PAID
        order.save()
        if new_status == Order.STATUS_COMPLETED and order.payment_method == Order.PAYMENT_COD:
            messages.success(
                request,
                f"Đơn COD {order.order_code} đã hoàn tất giao hàng và ghi nhận đã thu tiền.",
            )
        else:
            messages.success(
                request,
                f"Đã cập nhật đơn {order.order_code} sang '{order.get_order_status_display()}'.",
            )
    return redirect("orders:order_detail", order_code=order.order_code)


@seller_required
def payment_test_console_view(request, order_code: str | None = None):
    """
    Bàn mô phỏng đối soát thanh toán thử (chỉ dành cho quản trị viên và nhà bán chủ đơn,
    áp dụng cho đơn chuyển khoản):
    - Cho phép chạy 3 ca thử: đúng tiền, sai tiền, thông báo lặp.
    - Đơn COD không qua đối soát chuyển khoản.
    """
    base_qs = Order.objects.filter(payment_method=Order.PAYMENT_TRANSFER).select_related("vendor", "buyer")
    vendor = getattr(request.user, "vendor", None)
    if request.user.is_platform_admin:
        available_orders = base_qs.order_by("-created_at")[:30]
    elif vendor:
        available_orders = base_qs.filter(vendor=vendor).order_by("-created_at")[:30]
    else:
        raise PermissionDenied("Tài khoản chưa gắn gian hàng để đối soát.")

    selected_order = None
    if order_code:
        selected_order = get_object_or_404(Order, order_code=order_code)
        if not request.user.is_platform_admin and (not vendor or selected_order.vendor_id != vendor.id):
            raise PermissionDenied("Bạn không có quyền mở bàn đối soát cho đơn của gian hàng khác.")
    elif available_orders:
        selected_order = available_orders[0]

    if request.method == "POST" and selected_order:
        if selected_order.payment_method == Order.PAYMENT_COD:
            messages.warning(
                request,
                f"Đơn {selected_order.order_code} thanh toán COD nên không thực hiện đối soát chuyển khoản.",
            )
            return redirect("orders:order_detail", order_code=selected_order.order_code)

        action = request.POST.get("action", "simulate")
        if action == "admin_confirm_mismatch":
            if not request.user.is_platform_admin:
                raise PermissionDenied("Chỉ quản trị viên có quyền xử lý đơn sai lệch thanh toán.")
            reconcile_simulated_payment(
                order=selected_order,
                reference_code=selected_order.order_code,
                received_amount=selected_order.total_amount,
                callback_event_id=f"ADMIN-{uuid.uuid4().hex[:8].upper()}",
                note="Quản trị viên xác nhận đã đối soát bổ sung đủ số tiền.",
            )
            messages.success(request, f"Quản trị viên đã xác nhận bổ sung thanh toán cho đơn {selected_order.order_code}.")
            return redirect("orders:payment_test_order", order_code=selected_order.order_code)

        scenario = request.POST.get("scenario", "custom")
        ref_code = (request.POST.get("reference_code") or selected_order.order_code).strip()
        callback_id = (request.POST.get("callback_event_id") or "").strip() or f"EVT-{uuid.uuid4().hex[:8].upper()}"

        if scenario == "matched":
            ref_code = selected_order.order_code
            received_amount = selected_order.total_amount
            note = "Chuyển khoản đúng mã và đúng số tiền."
        elif scenario == "mismatched":
            raw_received = (request.POST.get("received_amount") or "").strip()
            try:
                received_amount = int(raw_received)
            except ValueError:
                messages.error(request, "Vui lòng nhập số tiền thực nhận hợp lệ (khác số tiền kỳ vọng).")
                return redirect("orders:payment_test_order", order_code=selected_order.order_code)
            if received_amount < 0 or received_amount == selected_order.total_amount:
                exp_fmt = f"{selected_order.total_amount:,}".replace(",", ".")
                messages.error(
                    request,
                    f"Số tiền thực nhận phải khác số tiền kỳ vọng ({exp_fmt}đ).",
                )
                return redirect("orders:payment_test_order", order_code=selected_order.order_code)
            ref_code = selected_order.order_code
            rec_fmt = f"{received_amount:,}".replace(",", ".")
            exp_fmt = f"{selected_order.total_amount:,}".replace(",", ".")
            note = f"Sai số tiền (nhận {rec_fmt}đ / kỳ vọng {exp_fmt}đ) -> Giữ trạng thái chờ kiểm tra."
        elif scenario == "duplicate":
            last_tx = selected_order.payment_transactions.first()
            if last_tx:
                callback_id = last_tx.callback_event_id
                ref_code = last_tx.reference_code
                received_amount = last_tx.received_amount
                note = "Gửi lặp lại callback_event_id."
            else:
                received_amount = selected_order.total_amount
                note = "Chưa có giao dịch trước đó, ghi nhận lần đầu."
        else:
            try:
                received_amount = int(request.POST.get("received_amount") or selected_order.total_amount)
            except ValueError:
                received_amount = 0
            note = "Đối soát thủ công."

        tx, is_dup = reconcile_simulated_payment(
            order=selected_order,
            reference_code=ref_code,
            received_amount=received_amount,
            callback_event_id=callback_id,
            note=note,
        )
        if is_dup:
            messages.warning(
                request,
                f"Thông báo lặp (callback_event_id={callback_id}) đã bị bỏ qua. Không ghi nhận trùng khoản thu!",
            )
        elif tx.result == PaymentTransaction.RESULT_MATCHED:
            messages.success(
                request,
                f"Đối soát KHỚP cho đơn {selected_order.order_code}: {received_amount:,}đ. Trạng thái tiền -> Đã thu.".replace(",", "."),
            )
        else:
            messages.error(
                request,
                f"Đối soát SAI LỆCH cho đơn {selected_order.order_code}: nhận {received_amount:,}đ / cần {selected_order.total_amount:,}đ. Giữ trạng thái Chờ kiểm tra.".replace(",", "."),
            )
        return redirect("orders:payment_test_order", order_code=selected_order.order_code)

    transactions = selected_order.payment_transactions.all() if selected_order else []
    return render(
        request,
        "orders/payment_test.html",
        {
            "available_orders": available_orders,
            "selected_order": selected_order,
            "transactions": transactions,
        },
    )


@login_required
def rfq_list_view(request):
    """Yêu cầu báo giá (RFQ) cho HTX/đơn số lượng lớn: tạo phiếu, nhà bán báo giá, HTX chấp nhận tạo đơn."""
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_rfq":
            form = RFQCreateForm(request.POST)
            if form.is_valid():
                rfq = form.save(commit=False)
                rfq.rfq_code = f"RFQ-{uuid.uuid4().hex[:6].upper()}"
                rfq.buyer = request.user
                rfq.vendor = rfq.product.vendor
                rfq.save()
                messages.success(request, f"Đã gửi phiếu yêu cầu báo giá {rfq.rfq_code} tới {rfq.vendor.name}.")
                return redirect("orders:rfq_list")
        elif action == "quote_rfq":
            rfq = get_object_or_404(RFQRequest, pk=request.POST.get("rfq_id"))
            vendor = getattr(request.user, "vendor", None)
            if not request.user.is_platform_admin and (not vendor or rfq.vendor_id != vendor.id):
                raise PermissionDenied("Không có quyền trả lời báo giá của gian hàng khác.")
            rfq.quoted_unit_price = int(request.POST.get("quoted_unit_price") or 260000)
            rfq.quoted_shipping_fee = int(request.POST.get("quoted_shipping_fee") or 300000)
            rfq.quote_valid_until = (timezone.now() + timezone.timedelta(days=7)).date()
            rfq.vendor_note = (request.POST.get("vendor_note") or "").strip()
            rfq.status = RFQRequest.STATUS_QUOTED
            rfq.save()
            messages.success(request, f"Đã gửi báo giá cho phiếu {rfq.rfq_code}.")
            return redirect("orders:rfq_list")
        elif action == "accept_rfq":
            with transaction.atomic():
                rfq = get_object_or_404(RFQRequest.objects.select_for_update(), pk=request.POST.get("rfq_id"))
                if rfq.buyer_id != request.user.id and not request.user.is_platform_admin:
                    raise PermissionDenied("Bạn không có quyền chấp nhận phiếu báo giá này.")
                if rfq.status != RFQRequest.STATUS_QUOTED or rfq.converted_order_id is not None:
                    messages.info(request, "Phiếu báo giá này đã được xử lý trước đó.")
                    return redirect("orders:rfq_list")
                product = Product.objects.select_for_update().get(pk=rfq.product_id)
                if product.stock < rfq.quantity:
                    messages.error(request, f"Tồn kho hiện còn {product.stock} bao, không đủ cho RFQ {rfq.quantity} bao.")
                    return redirect("orders:rfq_list")

                subtotal = rfq.quoted_unit_price * rfq.quantity
                shipping = rfq.quoted_shipping_fee or 0
                order = Order.objects.create(
                    order_code=generate_order_code(),
                    buyer=rfq.buyer,
                    vendor=rfq.vendor,
                    source_type=Order.SOURCE_RFQ,
                    delivery_mode=Order.DELIVERY_HTX,
                    delivery_address=rfq.delivery_location,
                    receiver_name=rfq.buyer.get_full_name().strip() or rfq.buyer.username,
                    receiver_phone=rfq.buyer.phone or "0900000000",
                    payment_method=Order.PAYMENT_COD,
                    order_status=Order.STATUS_CONFIRMED,
                    payment_status=Order.PAY_UNPAID,
                    subtotal_amount=subtotal,
                    shipping_fee=shipping,
                    discount_amount=0,
                    total_amount=subtotal + shipping,
                    commission_rate=Decimal("3.00"),
                    commission_amount=round(subtotal * 0.03),
                    note=f"Chuyển đổi từ phiếu báo giá {rfq.rfq_code}",
                )
                OrderItem.objects.create(
                    order=order,
                    product=product,
                    product_name_snapshot=product.name,
                    sku_snapshot=product.sku,
                    quantity=rfq.quantity,
                    unit_price=rfq.quoted_unit_price,
                    line_total=subtotal,
                )
                product.stock -= rfq.quantity
                product.save(update_fields=["stock"])
                rfq.status = RFQRequest.STATUS_ACCEPTED
                rfq.converted_order = order
                rfq.save(update_fields=["status", "converted_order"])
                messages.success(request, f"Đã chấp nhận báo giá và tạo đơn hàng {order.order_code}.")
                return redirect("orders:order_detail", order_code=order.order_code)
    else:
        initial = {}
        if request.GET.get("product"):
            initial["product"] = request.GET.get("product")
        if request.user.address:
            initial["delivery_location"] = request.user.address
        form = RFQCreateForm(initial=initial)

    if request.user.is_platform_admin:
        rfqs = RFQRequest.objects.select_related("buyer", "vendor", "product", "converted_order")
    elif request.user.is_seller and hasattr(request.user, "vendor"):
        rfqs = RFQRequest.objects.filter(vendor=request.user.vendor).select_related("buyer", "vendor", "product", "converted_order")
    else:
        rfqs = RFQRequest.objects.filter(buyer=request.user).select_related("buyer", "vendor", "product", "converted_order")

    return render(request, "orders/rfq_list.html", {"form": form, "rfqs": rfqs})


@seller_required
def complaints_manage_view(request):
    """Nhà bán (cho đơn thuộc gian hàng mình) và Quản trị viên (toàn sàn) xử lý khiếu nại."""
    vendor = getattr(request.user, "vendor", None)
    if not request.user.is_platform_admin and not vendor:
        raise PermissionDenied("Tài khoản chưa gắn gian hàng để xử lý khiếu nại.")

    if request.method == "POST":
        complaint = get_object_or_404(Complaint.objects.select_related("order", "order__vendor"), pk=request.POST.get("complaint_id"))
        if not request.user.is_platform_admin:
            if not complaint.order or complaint.order.vendor_id != vendor.id:
                raise PermissionDenied("Bạn không có quyền xử lý khiếu nại của gian hàng khác.")

        new_status = (request.POST.get("status") or "").strip()
        resolution_note = (request.POST.get("resolution_note") or "").strip()
        valid_statuses = dict(Complaint.STATUS_CHOICES)
        if new_status not in valid_statuses:
            messages.error(request, "Trạng thái xử lý khiếu nại không hợp lệ.")
            return redirect("orders:complaints_manage")

        complaint.status = new_status
        complaint.resolution_note = resolution_note
        complaint.handled_by = request.user
        complaint.save(update_fields=["status", "resolution_note", "handled_by", "updated_at"])
        messages.success(
            request,
            f"Đã cập nhật khiếu nại #{complaint.id} (đơn {complaint.order_code}) sang '{valid_statuses[new_status]}'.",
        )
        return redirect("orders:complaints_manage")

    status_filter = (request.GET.get("trang_thai") or "").strip()
    q = (request.GET.get("q") or "").strip()

    complaints = Complaint.objects.select_related("order", "order__vendor", "reporter", "handled_by")
    if not request.user.is_platform_admin:
        complaints = complaints.filter(order__vendor=vendor)
    if status_filter:
        complaints = complaints.filter(status=status_filter)
    if q:
        complaints = complaints.filter(
            Q(order_code__icontains=q)
            | Q(reporter_name__icontains=q)
            | Q(reporter_phone__icontains=q)
            | Q(description__icontains=q)
        )

    return render(
        request,
        "orders/complaints_manage.html",
        {
            "complaints": complaints,
            "status_choices": Complaint.STATUS_CHOICES,
            "status_filter": status_filter,
            "q": q,
            "vendor": vendor,
        },
    )
