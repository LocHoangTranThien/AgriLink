from datetime import timedelta
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from catalog.models import Category, PriceTier, Product, Vendor, VendorReview
from groupbuy.models import GroupBuyCampaign, GroupBuyParticipation
from orders.models import Coupon, Order, OrderItem, RFQRequest


class Command(BaseCommand):
    help = (
        "Nap du lieu mau chuan M02 cho AgriLink (2 gian hang, 2 nguoi mua + HTX, "
        "san pham bao 25 kg co bac gia si, dot gom HTX va ma giam gia). "
        "Lenh chay lai nhieu lan van giu nguyen so ban ghi (idempotent)."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        now = timezone.now()

        # 1. Tai khoan quan tri, 2 nha ban va 2 nguoi mua + 1 HTX
        admin_user, _ = User.objects.update_or_create(
            username="admin",
            defaults={
                "email": "admin@agrilink.vn",
                "first_name": "Quản trị",
                "last_name": "AgriLink",
                "role": User.ROLE_ADMIN,
                "buyer_type": User.BUYER_COOP,
                "phone": "0901000001",
                "address": "Văn phòng điều phối AgriLink, Cần Thơ",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        admin_user.set_password("Admin@123")
        admin_user.save()

        seller_xanh, _ = User.objects.update_or_create(
            username="seller_xanh",
            defaults={
                "email": "xanh@agrilink.vn",
                "first_name": "Minh",
                "last_name": "Phân bón Xanh",
                "role": User.ROLE_SELLER,
                "phone": "0902111222",
                "address": "KCN Trà Nóc, Bình Thủy, Cần Thơ",
            },
        )
        seller_xanh.set_password("Seller@123")
        seller_xanh.save()

        seller_phusa, _ = User.objects.update_or_create(
            username="seller_phusa",
            defaults={
                "email": "phusa@agrilink.vn",
                "first_name": "Hùng",
                "last_name": "Sinh học Phù Sa",
                "role": User.ROLE_SELLER,
                "phone": "0903333444",
                "address": "Cụm CN Sa Đéc, Đồng Tháp",
            },
        )
        seller_phusa.set_password("Seller@123")
        seller_phusa.save()

        buyer_an, _ = User.objects.update_or_create(
            username="buyer_an",
            defaults={
                "email": "an.nongdan@agrilink.vn",
                "first_name": "Văn An",
                "last_name": "Nguyễn",
                "role": User.ROLE_BUYER,
                "buyer_type": User.BUYER_HOUSEHOLD,
                "phone": "0911222333",
                "address": "Ấp Tân Lợi, Huyện Vị Thủy, Hậu Giang",
                "cooperative_name": "HTX Nông nghiệp Tân Phú",
            },
        )
        buyer_an.set_password("Buyer@123")
        buyer_an.save()

        buyer_binh, _ = User.objects.update_or_create(
            username="buyer_binh",
            defaults={
                "email": "binh.nongdan@agrilink.vn",
                "first_name": "Thị Bình",
                "last_name": "Trần",
                "role": User.ROLE_BUYER,
                "buyer_type": User.BUYER_HOUSEHOLD,
                "phone": "0912444555",
                "address": "Xã Thới Hưng, Cờ Đỏ, Cần Thơ",
                "cooperative_name": "HTX Nông nghiệp Tân Phú",
            },
        )
        buyer_binh.set_password("Buyer@123")
        buyer_binh.save()

        htx_tanphu, _ = User.objects.update_or_create(
            username="htx_tanphu",
            defaults={
                "email": "htx.tanphu@agrilink.vn",
                "first_name": "Đại diện",
                "last_name": "HTX Tân Phú",
                "role": User.ROLE_BUYER,
                "buyer_type": User.BUYER_COOP,
                "phone": "0913666777",
                "address": "Kho tập kết HTX Tân Phú, Thoại Sơn, An Giang",
                "cooperative_name": "HTX Nông nghiệp Tân Phú",
            },
        )
        htx_tanphu.set_password("Buyer@123")
        htx_tanphu.save()

        # 2. Danh muc san pham
        cat_organic, _ = Category.objects.update_or_create(
            code="CAT-PHC",
            defaults={
                "name": "Phân hữu cơ đóng bao 25 kg",
                "slug": "phan-huu-co",
                "description": "Phân hữu cơ vi sinh và hữu cơ khoáng đóng bao 25 kg chuẩn nguồn gốc từ nhà sản xuất.",
                "meta_title": "Phân hữu cơ đóng bao 25 kg giá sỉ | AgriLink",
                "meta_description": "So sánh giá sỉ theo bậc và nguồn gốc phân hữu cơ bao 25 kg trực tiếp từ nhà sản xuất.",
            },
        )
        cat_npk, _ = Category.objects.update_or_create(
            code="CAT-NPK",
            defaults={
                "name": "Phân NPK & Cải tạo đất",
                "slug": "phan-npk-cai-tao-dat",
                "description": "Phân NPK sinh học và chế phẩm cải tạo đất phục vụ cây ăn trái và lúa.",
                "meta_title": "Phân NPK sinh học & cải tạo đất bao 25 kg | AgriLink",
                "meta_description": "Đặt mua trực tiếp hoặc gom đơn HTX phân NPK sinh học đóng bao 25 kg minh bạch phí giao.",
            },
        )

        # 3. Hai gian hang doc lap da duoc duyet
        vendor_xanh, _ = Vendor.objects.update_or_create(
            code="NCC-XANH",
            defaults={
                "owner": seller_xanh,
                "name": "Phân bón Hữu cơ Xanh Miền Tây",
                "slug": "huu-co-xanh-mien-tay",
                "province": "Cần Thơ",
                "address": "Lô B4, KCN Trà Nóc, Bình Thủy, Cần Thơ",
                "phone": "0902111222",
                "business_license": "GPKD-1801234567",
                "description": "Nhà sản xuất trực tiếp phân hữu cơ vi sinh ủ hoai và NPK sinh học cho vùng ĐBSCL.",
                "is_approved": True,
            },
        )
        vendor_phusa, _ = Vendor.objects.update_or_create(
            code="NCC-PHUSA",
            defaults={
                "owner": seller_phusa,
                "name": "Vật tư Sinh học Phù Sa",
                "slug": "sinh-hoc-phu-sa",
                "province": "Đồng Tháp",
                "address": "Đường ĐT848, Cụm CN Sa Đéc, Đồng Tháp",
                "phone": "0903333444",
                "business_license": "GPKD-1409876543",
                "description": "Chuyên phân hữu cơ khoáng trùn quế và chế phẩm vi sinh cải tạo đất phèn.",
                "is_approved": True,
            },
        )

        # 4. San pham bao 25 kg va bac gia si
        products_spec = [
            {
                "sku": "PBHC-25-XANH",
                "vendor": vendor_xanh,
                "category": cat_organic,
                "name": "Phân hữu cơ vi sinh Xanh Miệt Vườn",
                "slug": "phan-huu-co-vi-sinh-xanh-miet-vuon-25kg",
                "bag_weight_kg": 25,
                "unit_label": "bao 25 kg",
                "origin": "Nhà máy Trà Nóc, Cần Thơ (ủ hoai 45 ngày, bổ sung Trichoderma)",
                "npk_or_nutrient_info": "Chất hữu cơ 25% | Axit Humic 3.5% | Trichoderma 10^6 CFU/g",
                "delivery_methods": "Giao tận nơi (60.000đ/đơn) hoặc tập kết HTX (15.000đ/hộ)",
                "stock": 500,
                "base_price": 300000,
                "shipping_fee_per_order": 60000,
                "image_url": "/static/img/bag-organic-green.svg",
                "image_alt": "Phân hữu cơ vi sinh Xanh Miệt Vườn bao 25 kg chính hãng Cần Thơ",
                "meta_title": "Phân hữu cơ vi sinh Xanh Miệt Vườn 25 kg giá sỉ | AgriLink",
                "meta_description": "Giá sỉ từ 270.000đ/bao 25 kg khi mua từ 50 bao hoặc gom đơn HTX 265.000đ/bao.",
                "description": "Phù hợp bón lót và bón thúc cây ăn trái, rau màu, lúa hữu cơ. Công bố đầy đủ chỉ tiêu vi sinh và chứng nhận hợp quy.",
                "tiers": [
                    (1, 9, 300000),
                    (10, 49, 285000),
                    (50, None, 270000),
                ],
            },
            {
                "sku": "PBHC-25-PHUSA",
                "vendor": vendor_phusa,
                "category": cat_organic,
                "name": "Phân hữu cơ khoáng Phù Sa Đậm Đặc",
                "slug": "phan-huu-co-khoang-phu-sa-dam-dac-25kg",
                "bag_weight_kg": 25,
                "unit_label": "bao 25 kg",
                "origin": "Nhà máy Sa Đéc, Đồng Tháp (bùn khoáng + phân trùn quế)",
                "npk_or_nutrient_info": "Chất hữu cơ 28% | NPK 3-2-2 | Canxi-Silic 4%",
                "delivery_methods": "Giao tận nơi (65.000đ/đơn) hoặc tập kết HTX (15.000đ/hộ)",
                "stock": 450,
                "base_price": 310000,
                "shipping_fee_per_order": 65000,
                "image_url": "/static/img/bag-mineral-brown.svg",
                "image_alt": "Phân hữu cơ khoáng Phù Sa Đậm Đặc bao 25 kg Đồng Tháp",
                "meta_title": "Phân hữu cơ khoáng Phù Sa Đậm Đặc 25 kg giá sỉ | AgriLink",
                "meta_description": "So sánh giá theo bậc 1-9, 10-49 và từ 50 bao 25 kg của Vật tư Sinh học Phù Sa.",
                "description": "Bổ sung trung vi lượng Canxi-Silic giúp cứng cây, chống đổ ngã và tăng độ phì nhiêu cho đất phù sa.",
                "tiers": [
                    (1, 9, 310000),
                    (10, 49, 292000),
                    (50, None, 275000),
                ],
            },
            {
                "sku": "NPK-25-XANH",
                "vendor": vendor_xanh,
                "category": cat_npk,
                "name": "Phân NPK Sinh Học Xanh 16-16-8+TE",
                "slug": "phan-npk-sinh-hoc-xanh-16-16-8-25kg",
                "bag_weight_kg": 25,
                "unit_label": "bao 25 kg",
                "origin": "Nhà máy Trà Nóc, Cần Thơ",
                "npk_or_nutrient_info": "Đạm 16% | Lân 16% | Kali 8% | Vi lượng TE",
                "delivery_methods": "Giao tận nơi hoặc tập kết HTX",
                "stock": 300,
                "base_price": 360000,
                "shipping_fee_per_order": 60000,
                "image_url": "/static/img/bag-npk-blue.svg",
                "image_alt": "Phân NPK Sinh Học Xanh 16-16-8+TE bao 25 kg",
                "meta_title": "Phân NPK Sinh Học Xanh 16-16-8+TE bao 25 kg | AgriLink",
                "meta_description": "Bảng giá sỉ theo số lượng NPK Sinh Học Xanh bao 25 kg giao tận nơi hoặc tại HTX.",
                "description": "Tan nhanh, ít thất thoát đạm, phù hợp giai đoạn đẻ nhánh và nuôi trái non.",
                "tiers": [
                    (1, 9, 360000),
                    (10, 49, 345000),
                    (50, None, 330000),
                ],
            },
            {
                "sku": "VS-25-PHUSA",
                "vendor": vendor_phusa,
                "category": cat_npk,
                "name": "Chế phẩm Cải tạo đất Vi sinh Phù Sa",
                "slug": "che-pham-cai-tao-dat-vi-sinh-phu-sa-25kg",
                "bag_weight_kg": 25,
                "unit_label": "bao 25 kg",
                "origin": "Nhà máy Sa Đéc, Đồng Tháp",
                "npk_or_nutrient_info": "Bacillus spp. 10^8 CFU/g | Dolomite mịn | Hữu cơ 18%",
                "delivery_methods": "Giao tận nơi hoặc tập kết HTX",
                "stock": 320,
                "base_price": 260000,
                "shipping_fee_per_order": 55000,
                "image_url": "/static/img/bag-soil-teal.svg",
                "image_alt": "Chế phẩm Cải tạo đất Vi sinh Phù Sa bao 25 kg",
                "meta_title": "Chế phẩm cải tạo đất Vi sinh Phù Sa 25 kg | AgriLink",
                "meta_description": "Hỗ trợ nâng pH đất phèn, giải độc hữu cơ với giá sỉ theo bậc minh bạch.",
                "description": "Dùng xử lý đất sau thu hoạch, giảm ngộ độc phèn và phục hồi hệ vi sinh vật có lợi.",
                "tiers": [
                    (1, 9, 260000),
                    (10, 49, 245000),
                    (50, None, 230000),
                ],
            },
        ]

        products_by_sku = {}
        for spec in products_spec:
            tiers = spec.pop("tiers")
            sku = spec["sku"]
            product, _ = Product.objects.update_or_create(sku=sku, defaults=spec)
            product.price_tiers.all().delete()
            for min_q, max_q, unit_p in tiers:
                PriceTier.objects.create(
                    product=product,
                    min_qty=min_q,
                    max_qty=max_q,
                    unit_price=unit_p,
                )
            products_by_sku[sku] = product

        # 5. Ma giam gia mau
        Coupon.objects.update_or_create(
            code="HTX20K",
            defaults={
                "description": "Hỗ trợ vận chuyển HTX giảm 20.000đ cho đơn từ 1.000.000đ",
                "discount_type": Coupon.DISCOUNT_FIXED,
                "discount_value": 20000,
                "min_order_amount": 1000000,
                "is_active": True,
            },
        )
        Coupon.objects.update_or_create(
            code="MUAHE5",
            defaults={
                "description": "Giảm 5% cho đơn vật tư từ 2.000.000đ",
                "discount_type": Coupon.DISCOUNT_PERCENT,
                "discount_value": 5,
                "min_order_amount": 2000000,
                "is_active": True,
            },
        )

        # 6. Hai dot gom don HTX mau (95/100 sap dat nguong & 90/100 qua han de demo chot/huy)
        c1, _ = GroupBuyCampaign.objects.update_or_create(
            code="GOM-HTX-TANPHU-01",
            defaults={
                "vendor": vendor_xanh,
                "product": products_by_sku["PBHC-25-XANH"],
                "title": "Đợt gom Phân hữu cơ vi sinh Xanh 25 kg tại HTX Tân Phú",
                "slug": "gom-phan-huu-co-xanh-htx-tan-phu",
                "group_unit_price": 265000,
                "shipping_fee_per_household": 15000,
                "pickup_point": "Kho HTX Nông nghiệp Tân Phú, Thoại Sơn, An Giang",
                "min_threshold_qty": 100,
                "deadline": now + timedelta(days=7),
                "status": GroupBuyCampaign.STATUS_OPEN,
                "description": (
                    "Đạt đủ 100 bao sẽ mở bước xác nhận cho các hộ. Giao tập trung 1 chuyến về kho HTX "
                    "để tiết kiệm phí vận chuyển còn 15.000đ/hộ."
                ),
            },
        )
        GroupBuyParticipation.objects.update_or_create(
            campaign=c1,
            buyer=htx_tanphu,
            defaults={"registered_qty": 50, "confirmed_qty": 0, "is_confirmed": False},
        )
        GroupBuyParticipation.objects.update_or_create(
            campaign=c1,
            buyer=buyer_an,
            defaults={"registered_qty": 45, "confirmed_qty": 0, "is_confirmed": False},
        )

        c2, _ = GroupBuyCampaign.objects.update_or_create(
            code="GOM-HTX-DAUHOI-90",
            defaults={
                "vendor": vendor_phusa,
                "product": products_by_sku["PBHC-25-PHUSA"],
                "title": "Đợt gom Phân hữu cơ Phù Sa 25 kg tại HTX Dầu Hơi (Demo hết hạn 90/100)",
                "slug": "gom-phan-huu-co-phu-sa-htx-dau-hoi-90",
                "group_unit_price": 270000,
                "shipping_fee_per_household": 15000,
                "pickup_point": "Sân kho HTX Dầu Hơi, Cao Lãnh, Đồng Tháp",
                "min_threshold_qty": 100,
                "deadline": now - timedelta(hours=2),
                "status": GroupBuyCampaign.STATUS_OPEN,
                "description": "Đợt mẫu có 90/100 bao và đã quá hạn để kiểm thử chốt hết hạn không tạo đơn hay khoản thu.",
            },
        )
        GroupBuyParticipation.objects.update_or_create(
            campaign=c2,
            buyer=htx_tanphu,
            defaults={"registered_qty": 50, "confirmed_qty": 50, "is_confirmed": True, "confirmed_at": now - timedelta(hours=5)},
        )
        GroupBuyParticipation.objects.update_or_create(
            campaign=c2,
            buyer=buyer_an,
            defaults={"registered_qty": 40, "confirmed_qty": 40, "is_confirmed": True, "confirmed_at": now - timedelta(hours=4)},
        )

        # 7. Phieu yeu cau bao gia (RFQ) mau cho HTX
        RFQRequest.objects.update_or_create(
            rfq_code="RFQ-HTX-001",
            defaults={
                "buyer": htx_tanphu,
                "vendor": vendor_xanh,
                "product": products_by_sku["PBHC-25-XANH"],
                "quantity": 120,
                "delivery_location": "Kho HTX Nông nghiệp Tân Phú, Thoại Sơn, An Giang",
                "desired_delivery_date": (now + timedelta(days=10)).date(),
                "buyer_note": "Cần giao 1 xe tải 3 tấn về kho HTX trước vụ Đông Xuân.",
                "status": RFQRequest.STATUS_QUOTED,
                "quoted_unit_price": 262000,
                "quoted_shipping_fee": 350000,
                "quote_valid_until": (now + timedelta(days=5)).date(),
                "vendor_note": "Đã chiết khấu thêm cho lô 120 bao, giao nguyên xe tận kho HTX.",
            },
        )

        # 8. Don hang hoan tat va danh gia mau cho bang xep hang nha ban
        sample_reviews = [
            {
                "order_code": "AGL-SEED-REV-01",
                "buyer": htx_tanphu,
                "vendor": vendor_xanh,
                "product": products_by_sku["PBHC-25-XANH"],
                "qty": 20,
                "unit_price": 285000,
                "rating": 5,
                "delivery_rating": 5,
                "quality_rating": 5,
                "comment": "Giao về kho HTX đúng giờ, bao 25 kg khô ráo, đủ cân.",
                "seller_reply": "Cảm ơn HTX Tân Phú đã tin dùng lô hàng vụ Đông Xuân!",
            },
            {
                "order_code": "AGL-SEED-REV-02",
                "buyer": buyer_binh,
                "vendor": vendor_xanh,
                "product": products_by_sku["NPK-25-XANH"],
                "qty": 10,
                "unit_price": 345000,
                "rating": 5,
                "delivery_rating": 4,
                "quality_rating": 5,
                "comment": "Hạt phân đồng đều, tư vấn kỹ thuật rõ ràng.",
                "seller_reply": "",
            },
            {
                "order_code": "AGL-SEED-REV-03",
                "buyer": htx_tanphu,
                "vendor": vendor_phusa,
                "product": products_by_sku["PBHC-25-PHUSA"],
                "qty": 12,
                "unit_price": 292000,
                "rating": 4,
                "delivery_rating": 4,
                "quality_rating": 4,
                "comment": "Chất lượng ổn, giao trễ hơn hẹn nửa ngày do mưa.",
                "seller_reply": "Cảm ơn góp ý của HTX, xưởng sẽ chủ động xe sớm hơn.",
            },
        ]
        for sr in sample_reviews:
            subtotal = sr["qty"] * sr["unit_price"]
            order_obj, _ = Order.objects.update_or_create(
                order_code=sr["order_code"],
                defaults={
                    "buyer": sr["buyer"],
                    "vendor": sr["vendor"],
                    "source_type": Order.SOURCE_DIRECT,
                    "delivery_mode": Order.DELIVERY_HTX,
                    "delivery_address": sr["buyer"].address or "Kho HTX",
                    "receiver_name": sr["buyer"].get_full_name().strip() or sr["buyer"].username,
                    "receiver_phone": sr["buyer"].phone or "0900000000",
                    "payment_method": Order.PAYMENT_COD,
                    "order_status": Order.STATUS_COMPLETED,
                    "payment_status": Order.PAY_PAID,
                    "subtotal_amount": subtotal,
                    "shipping_fee": 15000,
                    "discount_amount": 0,
                    "total_amount": subtotal + 15000,
                },
            )
            if not order_obj.items.exists():
                OrderItem.objects.create(
                    order=order_obj,
                    product=sr["product"],
                    product_name_snapshot=sr["product"].name,
                    sku_snapshot=sr["product"].sku,
                    quantity=sr["qty"],
                    unit_price=sr["unit_price"],
                    line_total=subtotal,
                )
            VendorReview.objects.update_or_create(
                order=order_obj,
                defaults={
                    "vendor": sr["vendor"],
                    "buyer": sr["buyer"],
                    "rating": sr["rating"],
                    "delivery_rating": sr["delivery_rating"],
                    "quality_rating": sr["quality_rating"],
                    "comment": sr["comment"],
                    "seller_reply": sr["seller_reply"],
                    "replied_at": now if sr["seller_reply"] else None,
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Da nap du lieu mau AgriLink thanh cong: "
                f"{Vendor.objects.count()} gian hang, "
                f"{Product.objects.count()} san pham, "
                f"{GroupBuyCampaign.objects.count()} dot gom."
            )
        )
