from datetime import timedelta
import json
import re
from unittest.mock import MagicMock, patch
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import GmailOAuthCredential, PasswordResetOTP, User
from catalog.models import Category, PriceTier, Product, Vendor, VendorReview
from catalog.pricing import calculate_tier_pricing
from groupbuy.models import GroupBuyCampaign, GroupBuyParticipation
from groupbuy.services import close_campaign
from orders.models import Cart, CartItem, Complaint, Order, PaymentTransaction


class AgriLinkEndToEndTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo")

    def test_m02_seed_demo_is_idempotent(self):
        v_before = Vendor.objects.count()
        p_before = Product.objects.count()
        u_before = User.objects.count()
        c_before = GroupBuyCampaign.objects.count()

        call_command("seed_demo")

        self.assertEqual(Vendor.objects.count(), v_before)
        self.assertEqual(Product.objects.count(), p_before)
        self.assertEqual(User.objects.count(), u_before)
        self.assertEqual(GroupBuyCampaign.objects.count(), c_before)
        self.assertEqual(v_before, 2)
        self.assertEqual(p_before, 4)

    def test_m03_m04_vendor_isolation_and_admin_moderation(self):
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        client = Client()
        self.assertTrue(client.login(username="seller_phusa", password="Seller@123"))

        # Nha ban B (Phu Sa) khong duoc sua san pham cua Nha ban A (Xanh)
        resp = client.get(reverse("catalog:product_edit", args=[p_xanh.id]))
        self.assertEqual(resp.status_code, 404)

        # Admin co the vao trang quan tri va tao danh muc
        admin_client = Client()
        self.assertTrue(admin_client.login(username="admin", password="Admin@123"))
        resp_admin = admin_client.post(
            reverse("catalog:admin_moderation"),
            {
                "action": "create_category",
                "code": "CAT-GIONG",
                "name": "Hạt giống lúa chất lượng cao",
                "description": "Danh mục kiểm thử",
            },
        )
        self.assertEqual(resp_admin.status_code, 302)
        self.assertTrue(Category.objects.filter(code="CAT-GIONG").exists())

    def test_m05_catalog_filter_empty_and_compare_25kg(self):
        client = Client()
        resp = client.get(reverse("catalog:product_list"), {"q": "khong-ton-tai-xyz"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Bỏ tất cả bộ lọc")

        p1 = Product.objects.get(sku="PBHC-25-XANH")
        p2 = Product.objects.get(sku="PBHC-25-PHUSA")
        cmp_resp = client.get(reverse("catalog:compare"), {"left": p1.id, "right": p2.id})
        self.assertEqual(cmp_resp.status_code, 200)
        self.assertContains(cmp_resp, p1.name)
        self.assertContains(cmp_resp, p2.name)

    def test_m06_tier_pricing_boundaries_9_10_49_50(self):
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        r9 = calculate_tier_pricing(p_xanh, 9)
        r10 = calculate_tier_pricing(p_xanh, 10)
        r49 = calculate_tier_pricing(p_xanh, 49)
        r50 = calculate_tier_pricing(p_xanh, 50)

        self.assertEqual(r9["unit_price"], 300000)
        self.assertEqual(r9["subtotal"], 2700000)
        self.assertEqual(r10["unit_price"], 285000)
        self.assertEqual(r10["subtotal"], 2850000)
        self.assertEqual(r49["unit_price"], 285000)
        self.assertEqual(r50["unit_price"], 270000)
        self.assertEqual(r50["subtotal"], 13500000)

    def test_m07_m08_m14_split_cart_snapshot_stock_idempotency_and_cross_access(self):
        buyer_an = User.objects.get(username="buyer_an")
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        p_phusa = Product.objects.get(sku="PBHC-25-PHUSA")
        initial_xanh_stock = p_xanh.stock
        initial_phusa_stock = p_phusa.stock

        cart, _ = Cart.objects.get_or_create(user=buyer_an)
        item_xanh = CartItem.objects.create(cart=cart, product=p_xanh, quantity=10)  # 285k * 10 = 2.850.000
        CartItem.objects.create(cart=cart, product=p_phusa, quantity=2)  # 310k * 2 = 620.000

        client = Client()
        self.assertTrue(client.login(username="buyer_an", password="Buyer@123"))

        cart_resp = client.get(reverse("orders:cart_detail"))
        self.assertContains(cart_resp, f'id="tiers-item-{item_xanh.id}"')

        post_data = {
            "receiver_name": "Nguyễn Văn An",
            "receiver_phone": "0911222333",
            "delivery_mode": Order.DELIVERY_DOOR,
            "delivery_address": "Vị Thủy, Hậu Giang",
            "payment_method": Order.PAYMENT_COD,
            "coupon_code": "HTX20K",
            "note": "Giao giờ hành chính",
            "idempotency_key": "KEY-TEST-DOUBLE-SUBMIT",
        }
        resp1 = client.post(reverse("orders:checkout"), post_data)
        self.assertEqual(resp1.status_code, 302)

        orders = list(Order.objects.filter(buyer=buyer_an).order_by("vendor_id"))
        self.assertEqual(len(orders), 2)

        # Bam dat lan 2 voi cung idempotency_key khong tao don trung
        CartItem.objects.create(cart=cart, product=p_xanh, quantity=1)
        resp2 = client.post(reverse("orders:checkout"), post_data)
        self.assertEqual(resp2.status_code, 302)
        self.assertEqual(Order.objects.filter(buyer=buyer_an).count(), 2)

        p_xanh.refresh_from_db()
        p_phusa.refresh_from_db()
        self.assertEqual(p_xanh.stock, initial_xanh_stock - 10)
        self.assertEqual(p_phusa.stock, initial_phusa_stock - 2)

        # COD moi dat van chua thu tien (M09)
        order_xanh = Order.objects.get(buyer=buyer_an, vendor=p_xanh.vendor)
        self.assertEqual(order_xanh.payment_status, Order.PAY_UNPAID)

        # Thay doi bang gia san pham sau khi mua -> don cu van giu don gia snapshot 285.000d
        PriceTier.objects.filter(product=p_xanh, min_qty=10).update(unit_price=299000)
        self.assertEqual(order_xanh.items.first().unit_price, 285000)

        # Khach B khong mo duoc don Khach A (M14)
        client_b = Client()
        self.assertTrue(client_b.login(username="buyer_binh", password="Buyer@123"))
        resp_cross_buyer = client_b.get(reverse("orders:order_detail", args=[order_xanh.order_code]))
        self.assertEqual(resp_cross_buyer.status_code, 403)

        # Shop B (Phu Sa) khong mo duoc hay cap nhat don Shop A (Xanh) (M08 & M14)
        client_shop_b = Client()
        self.assertTrue(client_shop_b.login(username="seller_phusa", password="Seller@123"))
        self.assertEqual(
            client_shop_b.get(reverse("orders:order_detail", args=[order_xanh.order_code])).status_code,
            403,
        )
        self.assertEqual(
            client_shop_b.post(
                reverse("orders:vendor_order_update", args=[order_xanh.order_code]),
                {"order_status": Order.STATUS_CONFIRMED},
            ).status_code,
            403,
        )

        # Vuot ton kho bi chan
        cart.items.all().delete()
        CartItem.objects.create(cart=cart, product=p_xanh, quantity=p_xanh.stock + 50)
        resp_over = client.post(
            reverse("orders:checkout"),
            {**post_data, "idempotency_key": "KEY-OVER-STOCK"},
        )
        self.assertEqual(resp_over.status_code, 200)
        self.assertContains(resp_over, "chỉ còn")

    def test_cod_sequential_workflow_without_reconciliation(self):
        buyer = User.objects.get(username="buyer_an")
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        cart, _ = Cart.objects.get_or_create(user=buyer)
        cart.items.all().delete()
        CartItem.objects.create(cart=cart, product=p_xanh, quantity=5)

        buyer_cli = Client()
        self.assertTrue(buyer_cli.login(username="buyer_an", password="Buyer@123"))
        buyer_cli.post(
            reverse("orders:checkout"),
            {
                "receiver_name": "Nguyễn Văn An",
                "receiver_phone": "0911222333",
                "delivery_mode": Order.DELIVERY_DOOR,
                "delivery_address": "Hậu Giang",
                "payment_method": Order.PAYMENT_COD,
                "coupon_code": "",
                "note": "COD không đối soát",
                "idempotency_key": "KEY-COD-FLOW-01",
            },
        )
        cod_order = Order.objects.get(buyer=buyer, idempotency_key="KEY-COD-FLOW-01")
        self.assertEqual(cod_order.order_status, Order.STATUS_PENDING)
        self.assertEqual(cod_order.payment_status, Order.PAY_UNPAID)

        # Chi tiet don COD khong hien thi khoi doi soat chuyen khoan
        detail_resp = buyer_cli.get(reverse("orders:order_detail", args=[cod_order.order_code]))
        self.assertNotContains(detail_resp, "Lịch sử đối soát thanh toán thử")
        self.assertNotContains(detail_resp, "Mở bàn đối soát thanh toán")

        # Nha ban khong duoc nhay coc tu Cho xac nhan -> Hoan tat
        seller_cli = Client()
        self.assertTrue(seller_cli.login(username="seller_xanh", password="Seller@123"))

        # Ban doi soat khong cho chay doi soat voi don COD
        seller_cli.post(
            reverse("orders:payment_test_order", args=[cod_order.order_code]),
            {"scenario": "matched", "callback_event_id": "EVT-COD-BLOCK"},
        )
        self.assertEqual(PaymentTransaction.objects.filter(order=cod_order).count(), 0)

        update_url = reverse("orders:vendor_order_update", args=[cod_order.order_code])
        seller_cli.post(update_url, {"order_status": Order.STATUS_COMPLETED})
        cod_order.refresh_from_db()
        self.assertEqual(cod_order.order_status, Order.STATUS_PENDING)

        # Quy trinh dung: Dat -> Nha ban xac nhan -> Giao hang -> Hoan tat (tu ghi da thu tien COD)
        seller_cli.post(update_url, {"order_status": Order.STATUS_CONFIRMED})
        cod_order.refresh_from_db()
        self.assertEqual(cod_order.order_status, Order.STATUS_CONFIRMED)
        self.assertEqual(cod_order.payment_status, Order.PAY_UNPAID)

        seller_cli.post(update_url, {"order_status": Order.STATUS_SHIPPING})
        cod_order.refresh_from_db()
        self.assertEqual(cod_order.order_status, Order.STATUS_SHIPPING)
        self.assertEqual(cod_order.payment_status, Order.PAY_UNPAID)

        seller_cli.post(update_url, {"order_status": Order.STATUS_COMPLETED})
        cod_order.refresh_from_db()
        self.assertEqual(cod_order.order_status, Order.STATUS_COMPLETED)
        self.assertEqual(cod_order.payment_status, Order.PAY_PAID)

    def test_vendor_reviews_permissions_and_ranking(self):
        buyer_an = User.objects.get(username="buyer_an")
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        vendor_xanh = p_xanh.vendor
        vendor_phusa = Vendor.objects.get(code="NCC-PHUSA")

        # 1. Bang xep hang nha ban sap xep NCC-XANH (5.0★) truoc NCC-PHUSA (4.0★)
        client = Client()
        rank_resp = client.get(reverse("catalog:vendor_ranking"))
        self.assertEqual(rank_resp.status_code, 200)
        body = rank_resp.content.decode("utf-8")
        self.assertLess(body.index(vendor_xanh.name), body.index(vendor_phusa.name))
        self.assertContains(rank_resp, "★ 5,0")
        self.assertContains(rank_resp, "★ 4,0")

        # 2. Don chua hoan tat khong duoc gui danh gia
        pending_order = Order.objects.create(
            order_code="AGL-REV-PENDING",
            buyer=buyer_an,
            vendor=vendor_phusa,
            delivery_address="Hậu Giang",
            receiver_name="An",
            receiver_phone="0911222333",
            payment_method=Order.PAYMENT_COD,
            order_status=Order.STATUS_PENDING,
            payment_status=Order.PAY_UNPAID,
            subtotal_amount=310000,
            shipping_fee=65000,
            total_amount=375000,
        )
        self.assertTrue(client.login(username="buyer_an", password="Buyer@123"))
        resp_pending = client.post(
            reverse("catalog:submit_vendor_review", args=[pending_order.order_code]),
            {"rating": 5, "delivery_rating": 5, "quality_rating": 5, "comment": "Thử sớm"},
        )
        self.assertEqual(resp_pending.status_code, 302)
        self.assertFalse(VendorReview.objects.filter(order=pending_order).exists())

        # 3. Chuyen sang hoan tat -> danh gia thanh cong; gui lai chi cap nhat khong trung
        pending_order.order_status = Order.STATUS_COMPLETED
        pending_order.save(update_fields=["order_status"])

        # Khach khac co danh gia don cua buyer_an -> 403
        other_client = Client()
        self.assertTrue(other_client.login(username="buyer_binh", password="Buyer@123"))
        resp_cross_buyer = other_client.post(
            reverse("catalog:submit_vendor_review", args=[pending_order.order_code]),
            {"rating": 1, "delivery_rating": 1, "quality_rating": 1, "comment": "Phá hoại"},
        )
        self.assertEqual(resp_cross_buyer.status_code, 403)

        client.post(
            reverse("catalog:submit_vendor_review", args=[pending_order.order_code]),
            {"rating": 5, "delivery_rating": 5, "quality_rating": 4, "comment": "Giao tốt"},
        )
        client.post(
            reverse("catalog:submit_vendor_review", args=[pending_order.order_code]),
            {"rating": 2, "delivery_rating": 2, "quality_rating": 3, "comment": "Cập nhật lại"},
        )
        self.assertEqual(VendorReview.objects.filter(order=pending_order).count(), 1)
        rev = VendorReview.objects.get(order=pending_order)
        self.assertEqual(rev.rating, 2)
        self.assertEqual(rev.comment, "Cập nhật lại")

        # 4. Chi chu gian hang moi phan hoi duoc danh gia cua minh (Shop A khong tra loi duoc don Shop B)
        seller_a = Client()
        self.assertTrue(seller_a.login(username="seller_xanh", password="Seller@123"))
        resp_cross_reply = seller_a.post(
            reverse("catalog:vendor_detail", args=[vendor_phusa.slug]),
            {"review_id": rev.id, "seller_reply": "Trả lời chéo"},
        )
        self.assertEqual(resp_cross_reply.status_code, 403)

        seller_b = Client()
        self.assertTrue(seller_b.login(username="seller_phusa", password="Seller@123"))
        resp_ok_reply = seller_b.post(
            reverse("catalog:vendor_detail", args=[vendor_phusa.slug]),
            {"review_id": rev.id, "seller_reply": "Cảm ơn góp ý, shop sẽ kiểm tra lại."},
        )
        self.assertEqual(resp_ok_reply.status_code, 302)
        rev.refresh_from_db()
        self.assertIn("Cảm ơn góp ý", rev.seller_reply)

        # Trang chi tiet san pham & trang gian hang hien thi diem danh gia
        prod_resp = client.get(reverse("catalog:product_detail", args=[p_xanh.slug]))
        self.assertContains(prod_resp, "★ 5,0")
        vendor_resp = client.get(reverse("catalog:vendor_detail", args=[vendor_xanh.slug]))
        self.assertContains(vendor_resp, "AGL-SEED-REV-01")

    def test_m09_payment_reconciliation_matched_mismatched_and_duplicate(self):
        buyer = User.objects.get(username="buyer_an")
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        order = Order.objects.create(
            order_code="AGL-TEST-PAY-01",
            buyer=buyer,
            vendor=p_xanh.vendor,
            delivery_address="Cần Thơ",
            receiver_name="An",
            receiver_phone="0911222333",
            payment_method=Order.PAYMENT_TRANSFER,
            order_status=Order.STATUS_PENDING,
            payment_status=Order.PAY_PENDING_VERIFY,
            subtotal_amount=2850000,
            shipping_fee=60000,
            total_amount=2910000,
        )
        url = reverse("orders:payment_test_order", args=[order.order_code])

        # Nguoi mua khong duoc mo ban doi soat (chi quan tri, nha ban)
        buyer_cli = Client()
        self.assertTrue(buyer_cli.login(username="buyer_an", password="Buyer@123"))
        self.assertEqual(buyer_cli.get(reverse("orders:payment_test_console")).status_code, 403)
        self.assertEqual(buyer_cli.get(url).status_code, 403)
        self.assertEqual(
            buyer_cli.post(url, {"scenario": "matched", "callback_event_id": "EVT-BUYER-BLOCK"}).status_code,
            403,
        )

        # Nha ban B khong duoc mo ban doi soat don cua Nha ban A
        other_seller = Client()
        self.assertTrue(other_seller.login(username="seller_phusa", password="Seller@123"))
        self.assertEqual(other_seller.get(url).status_code, 403)

        # Nha ban so huu don hoac quan tri moi mo duoc ban doi soat
        client = Client()
        self.assertTrue(client.login(username="seller_xanh", password="Seller@123"))
        console_resp = client.get(url)
        self.assertEqual(console_resp.status_code, 200)
        self.assertNotContains(console_resp, "(thiếu 50k)")
        self.assertNotContains(console_resp, "3. Gửi lặp callback gần nhất")

        # Bam sai so tien ma chua nhap hoac nhap bang ky vong -> bi tu choi, khong tao giao dich
        client.post(url, {"scenario": "mismatched", "callback_event_id": "EVT-EMPTY"})
        self.assertEqual(PaymentTransaction.objects.filter(order=order).count(), 0)
        client.post(
            url,
            {
                "scenario": "mismatched",
                "received_amount": str(order.total_amount),
                "callback_event_id": "EVT-EQUAL",
            },
        )
        self.assertEqual(PaymentTransaction.objects.filter(order=order).count(), 0)

        # Nhap thuc nhan khac ky vong -> mismatched (cho kiem tra)
        client.post(
            url,
            {
                "scenario": "mismatched",
                "received_amount": "2800000",
                "callback_event_id": "EVT-MISMATCH-1",
            },
        )
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PAY_MISMATCHED)
        mismatch_tx = PaymentTransaction.objects.get(callback_event_id="EVT-MISMATCH-1")
        self.assertNotIn("Ca thử", mismatch_tx.note)

        # Quan tri vien duyet bo sung -> tao giao dich xac nhan va chuyen paid
        admin_cli = Client()
        self.assertTrue(admin_cli.login(username="admin", password="Admin@123"))
        self.assertEqual(admin_cli.get(url).status_code, 200)
        admin_cli.post(url, {"action": "admin_confirm_mismatch"})
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PAY_PAID)
        self.assertEqual(PaymentTransaction.objects.filter(order=order, result=PaymentTransaction.RESULT_MATCHED).count(), 1)

        # Dung ma & dung tien -> paid, khong co chu "Ca thu 1:"
        client.post(url, {"scenario": "matched", "callback_event_id": "EVT-MATCH-1"})
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PAY_PAID)
        match_tx = PaymentTransaction.objects.get(callback_event_id="EVT-MATCH-1")
        self.assertNotIn("Ca thử", match_tx.note)
        tx_count_before = PaymentTransaction.objects.filter(order=order).count()

        # Gui lap callback_event_id o tang service van bo qua, khong ghi nhan trung
        from orders.services import reconcile_simulated_payment
        _, is_dup = reconcile_simulated_payment(
            order=order,
            reference_code=order.order_code,
            received_amount=order.total_amount,
            callback_event_id="EVT-MATCH-1",
        )
        self.assertTrue(is_dup)
        self.assertEqual(PaymentTransaction.objects.filter(order=order).count(), tx_count_before)

        # Quan tri xem duoc trang don nguoi mua, nguoi mua/nha ban bi chan 403
        self.assertEqual(buyer_cli.get(reverse("orders:admin_orders")).status_code, 403)
        self.assertEqual(client.get(reverse("orders:admin_orders")).status_code, 403)
        admin_orders_resp = admin_cli.get(reverse("orders:admin_orders"))
        self.assertEqual(admin_orders_resp.status_code, 200)
        self.assertContains(admin_orders_resp, order.order_code)

    def test_change_payment_method_and_cod_copy_cleanup(self):
        buyer = User.objects.get(username="buyer_an")
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        order = Order.objects.create(
            order_code="AGL-TEST-SWITCH-01",
            buyer=buyer,
            vendor=p_xanh.vendor,
            delivery_address="Hậu Giang",
            receiver_name="An",
            receiver_phone="0911222333",
            payment_method=Order.PAYMENT_COD,
            order_status=Order.STATUS_PENDING,
            payment_status=Order.PAY_UNPAID,
            subtotal_amount=300000,
            shipping_fee=60000,
            total_amount=360000,
        )
        cli = Client()
        self.assertTrue(cli.login(username="buyer_an", password="Buyer@123"))

        detail_cod = cli.get(reverse("orders:order_detail", args=[order.order_code]))
        self.assertNotContains(detail_cod, "(không cần đối soát chuyển khoản)")
        self.assertContains(detail_cod, "Đổi phương thức thanh toán")

        # Doi tu COD -> Chuyen khoan
        cli.post(
            reverse("orders:change_payment_method", args=[order.order_code]),
            {"payment_method": Order.PAYMENT_TRANSFER},
        )
        order.refresh_from_db()
        self.assertEqual(order.payment_method, Order.PAYMENT_TRANSFER)
        self.assertEqual(order.payment_status, Order.PAY_PENDING_VERIFY)

        # Doi lai Chuyen khoan -> COD
        cli.post(
            reverse("orders:change_payment_method", args=[order.order_code]),
            {"payment_method": Order.PAYMENT_COD},
        )
        order.refresh_from_db()
        self.assertEqual(order.payment_method, Order.PAYMENT_COD)
        self.assertEqual(order.payment_status, Order.PAY_UNPAID)

        # Khi don da thu tien hoac hoan tat thi khong cho doi phuong thuc thanh toan
        order.order_status = Order.STATUS_COMPLETED
        order.payment_status = Order.PAY_PAID
        order.save()
        cli.post(
            reverse("orders:change_payment_method", args=[order.order_code]),
            {"payment_method": Order.PAYMENT_TRANSFER},
        )
        order.refresh_from_db()
        self.assertEqual(order.payment_method, Order.PAYMENT_COD)

    def test_m10_m11_group_buy_edit_unlock_close_expire_and_idempotency(self):
        c1 = GroupBuyCampaign.objects.get(code="GOM-HTX-TANPHU-01")
        buyer_binh = User.objects.get(username="buyer_binh")
        initial_stock = c1.product.stock

        client_binh = Client()
        self.assertTrue(client_binh.login(username="buyer_binh", password="Buyer@123"))

        # Ho Binh dang ky 3 bao roi sua len 5 bao (95 + 5 = 100 -> mo xac nhan!)
        client_binh.post(reverse("groupbuy:participate", args=[c1.slug]), {"quantity": 3})
        client_binh.post(reverse("groupbuy:participate", args=[c1.slug]), {"quantity": 5})

        self.assertEqual(GroupBuyParticipation.objects.filter(campaign=c1, buyer=buyer_binh).count(), 1)
        part_binh = GroupBuyParticipation.objects.get(campaign=c1, buyer=buyer_binh)
        self.assertEqual(part_binh.registered_qty, 5)

        c1.refresh_from_db()
        self.assertEqual(c1.registered_qty, 100)
        self.assertEqual(c1.status, GroupBuyCampaign.STATUS_CONFIRMING)

        # Tat ca 3 ho xac nhan; Binh xac nhan 2 lan khong cong trung
        for uname in ("htx_tanphu", "buyer_an", "buyer_binh"):
            cli = Client()
            cli.login(username=uname, password="Buyer@123")
            cli.post(reverse("groupbuy:confirm", args=[c1.slug]))
        client_binh.post(reverse("groupbuy:confirm", args=[c1.slug]))

        c1.refresh_from_db()
        self.assertEqual(c1.confirmed_qty, 100)

        # Chot dot gom (lan 1 tao 3 don, lan 2 idempotent khong tao them)
        seller_cli = Client()
        self.assertTrue(seller_cli.login(username="seller_xanh", password="Seller@123"))
        seller_cli.post(reverse("groupbuy:close_campaign", args=[c1.slug]), {"action": "close"})
        seller_cli.post(reverse("groupbuy:close_campaign", args=[c1.slug]), {"action": "close"})

        c1.refresh_from_db()
        self.assertEqual(c1.status, GroupBuyCampaign.STATUS_CLOSED_SUCCESS)
        self.assertEqual(Order.objects.filter(group_buy=c1).count(), 3)
        c1.product.refresh_from_db()
        self.assertEqual(c1.product.stock, initial_stock - 100)

        # Dot het han o 90/100 bao: dong dot, khong tao don
        c2 = GroupBuyCampaign.objects.get(code="GOM-HTX-DAUHOI-90")
        res_exp = close_campaign(campaign=c2)
        self.assertEqual(res_exp["status"], GroupBuyCampaign.STATUS_CLOSED_EXPIRED)
        self.assertEqual(res_exp["orders_created"], 0)
        self.assertEqual(Order.objects.filter(group_buy=c2).count(), 0)

    def test_m12_m14_seo_guide_and_complaint_policy(self):
        client = Client()
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        resp_prod = client.get(reverse("catalog:product_detail", args=[p_xanh.slug]))
        self.assertContains(resp_prod, "<h1")
        self.assertContains(resp_prod, 'name="description"')
        self.assertContains(resp_prod, f'alt="{p_xanh.get_effective_alt()}"')

        resp_guide = client.get(reverse("pages:guide_group_buy"))
        self.assertEqual(resp_guide.status_code, 200)
        self.assertContains(resp_guide, "GOM-HTX-TANPHU-01")

        # Gui khieu nai theo ma don
        resp_policy = client.post(
            reverse("pages:policies"),
            {
                "order_code": "AGL-DEMO-404",
                "reporter_name": "Nguyễn Văn An",
                "reporter_phone": "0911222333",
                "reason": Complaint.REASON_SHORT,
                "description": "Thiếu 1 bao khi nhận tại điểm HTX.",
            },
        )
        self.assertEqual(resp_policy.status_code, 302)
        self.assertTrue(Complaint.objects.filter(order_code="AGL-DEMO-404").exists())

    def test_complaint_handling_by_seller_and_admin(self):
        buyer = User.objects.get(username="buyer_an")
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        p_phusa = Product.objects.get(sku="PBHC-25-PHUSA")

        order_xanh = Order.objects.create(
            order_code="AGL-CMP-XANH-01",
            buyer=buyer,
            vendor=p_xanh.vendor,
            delivery_address="Hậu Giang",
            receiver_name="An",
            receiver_phone="0911222333",
            subtotal_amount=300000,
            shipping_fee=60000,
            total_amount=360000,
        )
        order_phusa = Order.objects.create(
            order_code="AGL-CMP-PHUSA-01",
            buyer=buyer,
            vendor=p_phusa.vendor,
            delivery_address="Hậu Giang",
            receiver_name="An",
            receiver_phone="0911222333",
            subtotal_amount=310000,
            shipping_fee=65000,
            total_amount=375000,
        )
        cp_xanh = Complaint.objects.create(
            order_code=order_xanh.order_code,
            order=order_xanh,
            reporter=buyer,
            reporter_name="Nguyễn Văn An",
            reporter_phone="0911222333",
            reason=Complaint.REASON_SHORT,
            description="Thiếu 1 bao so với phiếu xuất.",
        )
        cp_phusa = Complaint.objects.create(
            order_code=order_phusa.order_code,
            order=order_phusa,
            reporter=buyer,
            reporter_name="Nguyễn Văn An",
            reporter_phone="0911222333",
            reason=Complaint.REASON_DAMAGED,
            description="Rách 1 bao khi bốc xếp.",
        )

        manage_url = reverse("orders:complaints_manage")

        # Nguoi mua bi chan 403
        buyer_cli = Client()
        self.assertTrue(buyer_cli.login(username="buyer_an", password="Buyer@123"))
        self.assertEqual(buyer_cli.get(manage_url).status_code, 403)

        # Nha ban Xanh chi thay khieu nai cua minh va khong xu ly duoc don cua Phu Sa
        seller_cli = Client()
        self.assertTrue(seller_cli.login(username="seller_xanh", password="Seller@123"))
        list_resp = seller_cli.get(manage_url)
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, order_xanh.order_code)
        self.assertNotContains(list_resp, order_phusa.order_code)

        cross_resp = seller_cli.post(
            manage_url,
            {
                "complaint_id": cp_phusa.id,
                "status": Complaint.STATUS_RESOLVED,
                "resolution_note": "Xử lý chéo",
            },
        )
        self.assertEqual(cross_resp.status_code, 403)

        # Nha ban Xanh cap nhat khieu nai cua gian hang minh -> hien thi tren don & chinh sach
        seller_cli.post(
            manage_url,
            {
                "complaint_id": cp_xanh.id,
                "status": Complaint.STATUS_RESOLVED,
                "resolution_note": "Đã giao bù 1 bao ngày 27/12.",
            },
        )
        cp_xanh.refresh_from_db()
        self.assertEqual(cp_xanh.status, Complaint.STATUS_RESOLVED)
        self.assertEqual(cp_xanh.handled_by.username, "seller_xanh")

        detail_resp = buyer_cli.get(reverse("orders:order_detail", args=[order_xanh.order_code]))
        self.assertContains(detail_resp, "Đã giao bù 1 bao ngày 27/12.")
        policy_resp = buyer_cli.get(reverse("pages:policies"))
        self.assertContains(policy_resp, "Đã giao bù 1 bao ngày 27/12.")

        # Quan tri vien thay va xu ly duoc moi khieu nai
        admin_cli = Client()
        self.assertTrue(admin_cli.login(username="admin", password="Admin@123"))
        admin_list = admin_cli.get(manage_url)
        self.assertContains(admin_list, order_xanh.order_code)
        self.assertContains(admin_list, order_phusa.order_code)
        admin_cli.post(
            manage_url,
            {
                "complaint_id": cp_phusa.id,
                "status": Complaint.STATUS_INVESTIGATING,
                "resolution_note": "Đang đối chiếu ảnh biên nhận với đơn vị vận chuyển.",
            },
        )
        cp_phusa.refresh_from_db()
        self.assertEqual(cp_phusa.status, Complaint.STATUS_INVESTIGATING)
        self.assertEqual(cp_phusa.handled_by.username, "admin")

    def test_forgot_password_email_otp_flow(self):
        client = Client()
        mail.outbox.clear()

        # Buoc 1: Nhap email -> gui ma OTP 6 so qua email
        resp1 = client.post(
            reverse("accounts:forgot_password"),
            {"email": "an.nongdan@agrilink.vn"},
        )
        self.assertEqual(resp1.status_code, 302)
        reset_page = client.get(reverse("accounts:reset_password_otp"))
        self.assertNotContains(reset_page, "Môi trường chạy thử chưa cấu hình SMTP")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["an.nongdan@agrilink.vn"])
        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        otp_code = match.group(1)

        # Nhap sai OTP -> tang so lan thu, khong doi mat khau
        wrong_code = "000000" if otp_code != "000000" else "999999"
        resp_wrong = client.post(
            reverse("accounts:reset_password_otp"),
            {
                "email": "an.nongdan@agrilink.vn",
                "otp_code": wrong_code,
                "new_password1": "NewPass@2026",
                "new_password2": "NewPass@2026",
            },
        )
        self.assertEqual(resp_wrong.status_code, 200)
        self.assertContains(resp_wrong, "Mã OTP chưa đúng")

        # Gui lai OTP -> ma cu bi vo hieu hoa, ma moi hoat dong
        client.post(
            reverse("accounts:reset_password_otp"),
            {"action": "resend", "email": "an.nongdan@agrilink.vn"},
        )
        self.assertEqual(len(mail.outbox), 2)
        new_match = re.search(r"\b(\d{6})\b", mail.outbox[1].body)
        self.assertIsNotNone(new_match)
        new_otp = new_match.group(1)

        # Nhap dung OTP moi -> dat lai mat khau thanh cong
        resp_ok = client.post(
            reverse("accounts:reset_password_otp"),
            {
                "email": "an.nongdan@agrilink.vn",
                "otp_code": new_otp,
                "new_password1": "NewPass@2026",
                "new_password2": "NewPass@2026",
            },
        )
        self.assertEqual(resp_ok.status_code, 302)

        # OTP da dung khong dung lai duoc nua
        otp_record = PasswordResetOTP.objects.filter(email="an.nongdan@agrilink.vn").first()
        self.assertTrue(otp_record.is_used)
        self.assertFalse(otp_record.verify_code(new_otp))

        # Dang nhap bang mat khau moi thanh cong
        login_cli = Client()
        self.assertTrue(login_cli.login(username="buyer_an", password="NewPass@2026"))

        # OTP het han bi tu choi
        expired_otp, exp_code = PasswordResetOTP.issue_for_user(User.objects.get(username="buyer_an"))
        expired_otp.expires_at = timezone.now() - timedelta(minutes=1)
        expired_otp.save(update_fields=["expires_at"])
        resp_exp = client.post(
            reverse("accounts:reset_password_otp"),
            {
                "email": "an.nongdan@agrilink.vn",
                "otp_code": exp_code,
                "new_password1": "AnotherPass@2026",
                "new_password2": "AnotherPass@2026",
            },
        )
        self.assertEqual(resp_exp.status_code, 200)
        self.assertContains(resp_exp, "hết hạn")

    def test_gmail_oauth_admin_only_and_api_email_backend(self):
        buyer_cli = Client()
        self.assertTrue(buyer_cli.login(username="buyer_an", password="Buyer@123"))
        self.assertEqual(buyer_cli.get(reverse("accounts:gmail_oauth_start")).status_code, 403)
        self.assertEqual(buyer_cli.get(reverse("accounts:gmail_oauth_callback")).status_code, 403)

        admin_cli = Client()
        self.assertTrue(admin_cli.login(username="admin", password="Admin@123"))

        with override_settings(GMAIL_CLIENT_ID="test-cid", GMAIL_CLIENT_SECRET="test-secret"):
            start_resp = admin_cli.get(reverse("accounts:gmail_oauth_start"))
            self.assertEqual(start_resp.status_code, 302)
            self.assertIn("accounts.google.com/o/oauth2/v2/auth", start_resp["Location"])
            state = admin_cli.session["gmail_oauth_state"]

            with patch(
                "accounts.views.exchange_code_for_tokens",
                return_value={"access_token": "acc-123", "refresh_token": "ref-xyz"},
            ), patch(
                "accounts.views.fetch_gmail_profile_email",
                return_value="sender@gmail.com",
            ):
                cb_resp = admin_cli.get(
                    reverse("accounts:gmail_oauth_callback"),
                    {"code": "auth-code-1", "state": state},
                )
            self.assertEqual(cb_resp.status_code, 302)
            cred = GmailOAuthCredential.objects.first()
            self.assertIsNotNone(cred)
            self.assertEqual(cred.refresh_token, "ref-xyz")
            self.assertEqual(cred.sender_email, "sender@gmail.com")

            # Test GmailAPIBackend refresh_token -> Gmail API messages/send
            from accounts.email_backend import GmailAPIBackend
            from django.core.mail import EmailMessage

            mock_token_resp = MagicMock()
            mock_token_resp.__enter__.return_value = mock_token_resp
            mock_token_resp.read.return_value = json.dumps({"access_token": "acc-fresh"}).encode("utf-8")

            mock_send_resp = MagicMock()
            mock_send_resp.__enter__.return_value = mock_send_resp
            mock_send_resp.status = 200

            with patch("urllib.request.urlopen", side_effect=[mock_token_resp, mock_send_resp]) as mock_open:
                backend = GmailAPIBackend()
                sent = backend.send_messages(
                    [EmailMessage("OTP Test", "Ma OTP: 654321", "no-reply@agrilink.vn", ["user@gmail.com"])]
                )
            self.assertEqual(sent, 1)
            self.assertEqual(mock_open.call_count, 2)
            send_req = mock_open.call_args_list[1][0][0]
            self.assertIn("gmail/v1/users/me/messages/send", send_req.full_url)
            self.assertEqual(send_req.headers["Authorization"], "Bearer acc-fresh")

    def test_all_primary_pages_render_200(self):
        client = Client()
        for url in [
            reverse("pages:home"),
            reverse("pages:guide_group_buy"),
            reverse("pages:policies"),
            reverse("catalog:product_list"),
            reverse("catalog:compare"),
            reverse("catalog:vendor_ranking"),
            reverse("groupbuy:campaign_list"),
            reverse("accounts:login"),
            reverse("accounts:register"),
            reverse("accounts:forgot_password"),
            reverse("accounts:reset_password_otp"),
        ]:
            self.assertEqual(client.get(url).status_code, 200, f"Failed on {url}")

        login_resp = client.get(reverse("accounts:login"))
        self.assertNotContains(login_resp, "Tài khoản thử nghiệm")

        self.assertTrue(client.login(username="seller_xanh", password="Seller@123"))
        for url in [
            reverse("catalog:vendor_dashboard"),
            reverse("catalog:product_create"),
            reverse("orders:vendor_orders"),
            reverse("orders:complaints_manage"),
            reverse("groupbuy:campaign_create"),
            reverse("orders:rfq_list"),
        ]:
            self.assertEqual(client.get(url).status_code, 200, f"Failed on {url}")

        # Danh muc trong form cap nhat san pham khop voi danh muc trang Vat tu nong nghiep
        from catalog.forms import ProductWithTiersForm
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        form = ProductWithTiersForm(instance=p_xanh)
        expected_cats = list(Category.objects.order_by("code", "name").values_list("id", "name"))
        self.assertEqual(list(form.fields["category"].queryset.values_list("id", "name")), expected_cats)
        self.assertIsNone(form.fields["category"].empty_label)
        list_resp = client.get(reverse("catalog:product_list"))
        self.assertEqual(
            list(list_resp.context["categories"].values_list("id", "name")),
            expected_cats,
        )

    def test_thousand_grouping_deadline_filter_and_expired_campaign_detail(self):
        client = Client()
        home = client.get(reverse("pages:home"))
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, "265.000đ")
        self.assertContains(home, "300.000đ")
        self.assertContains(home, "brand-mark")
        self.assertContains(home, "GOM-HTX-TANPHU-01")
        self.assertNotContains(home, "GOM-HTX-DAUHOI-90")

        guide = client.get(reverse("pages:guide_group_buy"))
        self.assertContains(guide, "GOM-HTX-TANPHU-01")
        self.assertNotContains(guide, "GOM-HTX-DAUHOI-90")

        expired = client.get(reverse("groupbuy:campaign_detail", args=["gom-phan-huu-co-phu-sa-htx-dau-hoi-90"]))
        self.assertEqual(expired.status_code, 200)
        self.assertContains(expired, "Đã qua hạn đăng ký")
        self.assertNotContains(expired, "Đang mở đăng ký")
        self.assertNotContains(expired, 'id="group-qty"')

    def test_checkout_preview_mode_and_simulated_qr_display(self):
        buyer = User.objects.get(username="buyer_an")
        p_xanh = Product.objects.get(sku="PBHC-25-XANH")
        p_phusa = Product.objects.get(sku="PBHC-25-PHUSA")
        cart, _ = Cart.objects.get_or_create(user=buyer)
        cart.items.all().delete()
        CartItem.objects.create(cart=cart, product=p_xanh, quantity=10)  # 2.850.000
        CartItem.objects.create(cart=cart, product=p_phusa, quantity=3)  # 930.000

        client = Client()
        self.assertTrue(client.login(username="buyer_an", password="Buyer@123"))

        payload = {
            "receiver_name": "Nguyễn Văn An",
            "receiver_phone": "0911222333",
            "delivery_mode": Order.DELIVERY_HTX,
            "delivery_address": "Kho HTX Tân Phú",
            "payment_method": Order.PAYMENT_TRANSFER,
            "coupon_code": "HTX20K",
            "note": "",
            "idempotency_key": "KEY-PREVIEW-3790K",
        }
        # Preview mode does not create any orders and checkout copy says "Chuyển khoản" cleanly
        preview_resp = client.post(reverse("orders:checkout"), {**payload, "preview": "1"})
        self.assertEqual(preview_resp.status_code, 200)
        self.assertNotContains(preview_resp, "mô phỏng có mã tham chiếu")
        self.assertContains(preview_resp, "3.790.000đ")
        self.assertContains(preview_resp, "30.000đ")
        self.assertEqual(Order.objects.filter(buyer=buyer).count(), 0)

        # Confirm checkout creates 2 vendor orders totaling 3.790.000d
        submit_resp = client.post(reverse("orders:checkout"), payload)
        self.assertEqual(submit_resp.status_code, 302)
        orders = list(Order.objects.filter(buyer=buyer))
        self.assertEqual(len(orders), 2)
        self.assertEqual(sum(o.total_amount for o in orders), 3790000)

        # Simulated QR displays on unpaid bank_transfer order detail; buyer does NOT see reconciliation console link
        detail_resp = client.get(reverse("orders:order_detail", args=[orders[0].order_code]))
        self.assertContains(detail_resp, "data-sim-qr=")
        self.assertContains(detail_resp, "QR mô phỏng")
        self.assertNotContains(detail_resp, "Mở bàn đối soát thanh toán")
        self.assertEqual(
            client.get(reverse("orders:payment_test_order", args=[orders[0].order_code])).status_code,
            403,
        )

        # Admin / owning vendor opens reconciliation console and sees QR
        admin_cli = Client()
        self.assertTrue(admin_cli.login(username="admin", password="Admin@123"))
        pay_resp = admin_cli.get(reverse("orders:payment_test_order", args=[orders[0].order_code]))
        self.assertContains(pay_resp, "data-sim-qr=")

    def test_out_of_stock_product_detail_state(self):
        Product.objects.filter(sku="VS-25-PHUSA").update(stock=0)
        client = Client()
        resp = client.get(reverse("catalog:product_detail", args=["che-pham-cai-tao-dat-vi-sinh-phu-sa-25kg"]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Đã hết hàng")
        self.assertContains(resp, "Hỏi giá / Đặt trước")
        self.assertNotContains(resp, ">Chọn số bao<")


class ImportCatalogDatasetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("import_catalog", skip_images=True)

    def test_import_catalog_counts_and_idempotency(self):
        self.assertEqual(Category.objects.count(), 12)
        self.assertEqual(Vendor.objects.filter(is_approved=True).count(), 17)
        self.assertEqual(Product.objects.filter(is_active=True).count(), 75)
        self.assertEqual(PriceTier.objects.count(), 225)
        self.assertEqual(GroupBuyCampaign.objects.count(), 4)

        # Re-running import_catalog must remain idempotent
        call_command("import_catalog", skip_images=True)
        self.assertEqual(Category.objects.count(), 12)
        self.assertEqual(Vendor.objects.filter(is_approved=True).count(), 17)
        self.assertEqual(Product.objects.filter(is_active=True).count(), 75)
        self.assertEqual(PriceTier.objects.count(), 225)

    def test_decimal_weights_filters_pagination_and_3_vendor_split(self):
        client = Client()
        # Filter 5g seed pack (0.005 kg) and 50kg inorganic fertilizer
        r_5g = client.get(reverse("catalog:product_list"), {"quy_cach": "0.005"})
        self.assertEqual(r_5g.status_code, 200)
        self.assertContains(r_5g, "Tên Lửa 108")
        self.assertContains(r_5g, "gói 5 g")

        r_50kg = client.get(reverse("catalog:product_list"), {"quy_cach": "50"})
        self.assertEqual(r_50kg.status_code, 200)
        self.assertContains(r_50kg, "Đầu Trâu 20-20-15+TE")

        # Pagination covers all 75 products (24 per page -> 4 pages)
        r_p4 = client.get(reverse("catalog:product_list"), {"trang": "4"})
        self.assertEqual(r_p4.status_code, 200)
        self.assertContains(r_p4, "Trang <strong>4</strong> / 4")

        # Home shows active real campaigns and hides expired GOM-HTX-CAMAU-90
        home = client.get(reverse("pages:home"))
        self.assertContains(home, "GOM-HTX-DAUTRAU-01")
        self.assertNotContains(home, "GOM-HTX-CAMAU-90")
        self.assertContains(home, "12 nhóm · 17 nhà sản xuất")

        # 3-vendor mixed cart (Bình Điền + Điền Trang + Vinaseed) splits into 3 orders
        buyer = User.objects.get(username="buyer_an")
        cart, _ = Cart.objects.get_or_create(user=buyer)
        cart.items.all().delete()
        CartItem.objects.create(cart=cart, product=Product.objects.get(slug="npk-dau-trau-20-20-15-te-50kg"), quantity=10)
        CartItem.objects.create(cart=cart, product=Product.objects.get(slug="trichoderma-dien-trang-dt02-1kg"), quantity=5)
        CartItem.objects.create(cart=cart, product=Product.objects.get(slug="hat-giong-lua-dai-thom-8-vinaseed-20kg"), quantity=2)

        self.assertTrue(client.login(username="buyer_an", password="Buyer@123"))
        resp = client.post(
            reverse("orders:checkout"),
            {
                "receiver_name": "Nguyễn Văn An",
                "receiver_phone": "0911222333",
                "delivery_mode": Order.DELIVERY_HTX,
                "delivery_address": "Kho HTX Tân Phú",
                "payment_method": Order.PAYMENT_COD,
                "coupon_code": "HTX20K",
                "note": "Đơn hỗn hợp 3 nhà sản xuất",
                "idempotency_key": "KEY-3-VENDOR-REAL",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Order.objects.filter(buyer=buyer).count(), 3)
