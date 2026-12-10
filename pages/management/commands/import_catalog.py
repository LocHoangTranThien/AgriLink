import csv
import textwrap
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from PIL import Image, ImageDraw, ImageFont

from accounts.models import User
from catalog.models import Category, PriceTier, Product, Vendor
from groupbuy.models import GroupBuyCampaign, GroupBuyParticipation
from orders.models import Coupon, RFQRequest


VENDOR_USERNAMES = {
    "0302975517": ("seller_binhdien", "Bình Điền"),
    "2001012298": ("seller_camau", "Đạm Cà Mau"),
    "0303165480": ("seller_phumy", "Phú Mỹ"),
    "0303126788": ("seller_quelam", "Quế Lâm"),
    "2600108471": ("seller_lamthao", "Lâm Thao"),
    "0304213842": ("seller_dientrang", "Điền Trang"),
    "0101449271": ("seller_vinaseed", "Vinaseed"),
    "0302634683": ("seller_ssc", "SSC"),
    "3701843814": ("seller_eastwest", "East-West Seed"),
    "3600224423": ("seller_cp", "C.P. Việt Nam"),
    "1100598642": ("seller_greenfeed", "GreenFeed"),
    "3701091716": ("seller_deheus", "De Heus"),
    "3600233178": ("seller_cargill", "Cargill"),
    "3600456424": ("seller_grobest", "Grobest"),
    "1400437290": ("seller_vietthang", "Việt Thắng"),
    "1800155195": ("seller_vemedim", "Vemedim"),
    "0108800192": ("seller_davoi", "Đá Vôi Hà Nam"),
}

CATEGORY_PALETTES = {
    "Phân hữu cơ & Vi sinh gốc": ("#eef5ee", "#1b6b3a", "#14532d", "#c2410c"),
    "Phân bón vô cơ (NPK, Đạm, Lân, Kali)": ("#ebf3fa", "#1b5a8a", "#123d5e", "#c2410c"),
    "Phân bón lá & Trung vi lượng": ("#eef7ec", "#2f7d32", "#1e5621", "#b45309"),
    "Chế phẩm vi sinh & Cải tạo đất": ("#eaf5f3", "#1c756c", "#12524c", "#c2410c"),
    "Hạt giống lúa & Cây lương thực": ("#faf5e6", "#9a6700", "#6e4900", "#1b6b3a"),
    "Hạt giống rau màu & Cây theo vụ": ("#eef7ef", "#2e7d32", "#1b5e20", "#d97706"),
    "Thức ăn gia súc (Heo, Bò)": ("#fbf1ea", "#a84418", "#782e0e", "#1b6b3a"),
    "Thức ăn gia cầm (Gà, Vịt)": ("#fbf4e8", "#b45309", "#7c3706", "#1b6b3a"),
    "Premix khoáng, Vitamin & Men tiêu hóa": ("#f2eef9", "#5b3a8a", "#3d2461", "#c2410c"),
    "Thức ăn tôm (Tôm thẻ, Tôm sú)": ("#e8f4f8", "#0e6b85", "#094a5c", "#c2410c"),
    "Thức ăn cá (Cá tra, Rô phi, Cá lóc)": ("#e9f2fa", "#155e95", "#0d3f66", "#c2410c"),
    "Xử lý nước, Đáy ao & Khoáng thủy sản": ("#e9f6f5", "#0f766e", "#0a524c", "#b45309"),
}


def _load_font(size: int, bold: bool = False):
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _generate_packaging_webp(
    out_path: Path,
    *,
    name: str,
    category_name: str,
    vendor_short: str,
    unit_label: str,
    spec_line: str,
):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bg, main_col, dark_col, accent_col = CATEGORY_PALETTES.get(
        category_name, ("#eef5ee", "#1b6b3a", "#14532d", "#c2410c")
    )
    w, h = 600, 450
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)

    unit_lower = unit_label.lower()
    # Silhouette matched to pack type (bao, gói, chai, can, hũ, lon)
    if unit_lower.startswith("chai"):
        # Bottle silhouette
        draw.rounded_rectangle([265, 34, 335, 68], radius=8, fill=dark_col, outline=dark_col, width=3)
        draw.polygon([(265, 68), (335, 68), (390, 120), (210, 120)], fill=main_col, outline=dark_col)
        draw.rounded_rectangle([198, 112, 402, 404], radius=28, fill=main_col, outline=dark_col, width=5)
        label_box = [220, 150, 380, 355]
    elif unit_lower.startswith("can"):
        # Jerrycan silhouette with handle
        draw.rounded_rectangle([215, 38, 285, 72], radius=8, fill=dark_col)
        draw.rounded_rectangle([320, 44, 415, 98], radius=14, fill=main_col, outline=dark_col, width=5)
        draw.rounded_rectangle([338, 60, 396, 84], radius=8, fill=bg)
        draw.rounded_rectangle([165, 74, 435, 406], radius=26, fill=main_col, outline=dark_col, width=5)
        label_box = [192, 132, 408, 354]
    elif unit_lower.startswith(("hũ", "lon")):
        # Jar / tin silhouette
        draw.rounded_rectangle([195, 58, 405, 102], radius=14, fill=dark_col, outline=dark_col, width=4)
        draw.rounded_rectangle([180, 96, 420, 398], radius=24, fill=main_col, outline=dark_col, width=5)
        label_box = [202, 138, 398, 354]
    elif unit_lower.startswith("gói"):
        # Stand-up pouch / foil sachet
        draw.rectangle([175, 42, 425, 74], fill=dark_col)
        draw.rounded_rectangle([175, 64, 425, 404], radius=18, fill=main_col, outline=dark_col, width=5)
        draw.line([(188, 58), (412, 58)], fill="#ffffff", width=2)
        label_box = [198, 114, 402, 348]
    else:
        # Heavy agricultural sack (bao 10/20/25/50 kg)
        draw.polygon([(165, 68), (205, 34), (395, 34), (435, 68)], fill=dark_col, outline=dark_col)
        for sx in range(215, 390, 18):
            draw.line([(sx, 50), (sx + 9, 50)], fill="#dceee0", width=3)
        draw.rounded_rectangle([146, 66, 454, 406], radius=30, fill=main_col, outline=dark_col, width=5)
        label_box = [174, 114, 426, 348]

    # Inner cream label panel
    draw.rounded_rectangle(label_box, radius=16, fill="#fbfcf9", outline="#dde5dc", width=2)

    cx = (label_box[0] + label_box[2]) // 2
    box_w = label_box[2] - label_box[0]
    f_vendor = _load_font(16, bold=True)
    f_title = _load_font(20 if box_w >= 210 else 17, bold=True)
    f_unit = _load_font(22, bold=True)
    f_spec = _load_font(13, bold=False)
    f_foot = _load_font(13, bold=True)

    # Vendor header pill on label
    draw.text((cx, label_box[1] + 22), vendor_short.upper(), font=f_vendor, fill=main_col, anchor="mm")
    draw.line([(label_box[0] + 20, label_box[1] + 38), (label_box[2] - 20, label_box[1] + 38)], fill="#e2e8e0", width=2)

    # Product title (wrapped up to 3 lines)
    wrap_chars = 18 if box_w >= 220 else 13
    title_lines = textwrap.wrap(name, width=wrap_chars)[:3]
    y_cursor = label_box[1] + 64
    for line in title_lines:
        draw.text((cx, y_cursor), line, font=f_title, fill="#162019", anchor="mm")
        y_cursor += 25

    # Unit badge
    draw.text((cx, label_box[3] - 58), unit_label.upper(), font=f_unit, fill=accent_col, anchor="mm")

    # Key spec snippet
    short_spec = spec_line.split(";")[0].strip()
    if len(short_spec) > 26:
        short_spec = short_spec[:25] + "…"
    draw.text((cx, label_box[3] - 24), short_spec, font=f_spec, fill="#495a4c", anchor="mm")

    # Bottom footer inside container (explicitly marked as placeholder)
    draw.text((cx, 378), "HÌNH MINH HỌA · AGRILINK", font=f_foot, fill="#f3f7f2", anchor="mm")

    img.save(out_path, format="WEBP", quality=84, method=4)


class Command(BaseCommand):
    help = (
        "Nap bo du lieu thuc te 3 bang (DanhMuc.csv, NhaSanXuat.csv, SanPham.csv) gom "
        "12 danh muc, 17 nha san xuat xac thuc MST va 75 san pham vao AgriLink (idempotent)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--data-dir",
            default=str(Path(settings.BASE_DIR) / "data"),
            help="Thu muc chua 3 tep DanhMuc.csv, NhaSanXuat.csv, SanPham.csv.",
        )
        parser.add_argument(
            "--keep-demo",
            action="store_true",
            help="Giu lai 2 gian hang va 4 san pham demo cu cua seed_demo.",
        )
        parser.add_argument(
            "--skip-images",
            action="store_true",
            help="Bo qua buoc sinh anh minh hoa .webp trong media/products/.",
        )
        parser.add_argument(
            "--overwrite-images",
            action="store_true",
            help="Ghi de ca cac tep .webp da ton tai trong media/products/.",
        )

    def _ensure_core_accounts_and_coupons(self):
        accounts_spec = [
            (
                "admin",
                {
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
                "Admin@123",
            ),
            (
                "buyer_an",
                {
                    "email": "an.nongdan@agrilink.vn",
                    "first_name": "Văn An",
                    "last_name": "Nguyễn",
                    "role": User.ROLE_BUYER,
                    "buyer_type": User.BUYER_HOUSEHOLD,
                    "phone": "0911222333",
                    "address": "Ấp Tân Lợi, Huyện Vị Thủy, Hậu Giang",
                    "cooperative_name": "HTX Nông nghiệp Tân Phú",
                },
                "Buyer@123",
            ),
            (
                "buyer_binh",
                {
                    "email": "binh.nongdan@agrilink.vn",
                    "first_name": "Thị Bình",
                    "last_name": "Trần",
                    "role": User.ROLE_BUYER,
                    "buyer_type": User.BUYER_HOUSEHOLD,
                    "phone": "0912444555",
                    "address": "Xã Thới Hưng, Cờ Đỏ, Cần Thơ",
                    "cooperative_name": "HTX Nông nghiệp Tân Phú",
                },
                "Buyer@123",
            ),
            (
                "htx_tanphu",
                {
                    "email": "htx.tanphu@agrilink.vn",
                    "first_name": "Đại diện",
                    "last_name": "HTX Tân Phú",
                    "role": User.ROLE_BUYER,
                    "buyer_type": User.BUYER_COOP,
                    "phone": "0913666777",
                    "address": "Kho tập kết HTX Tân Phú, Thoại Sơn, An Giang",
                    "cooperative_name": "HTX Nông nghiệp Tân Phú",
                },
                "Buyer@123",
            ),
        ]
        users = {}
        for username, defaults, pwd in accounts_spec:
            user, created = User.objects.update_or_create(username=username, defaults=defaults)
            if created or not user.has_usable_password():
                user.set_password(pwd)
                user.save(update_fields=["password"])
            users[username] = user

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
        return users

    def _clean_synthetic_demo_catalog(self):
        demo_skus = ["PBHC-25-XANH", "PBHC-25-PHUSA", "NPK-25-XANH", "VS-25-PHUSA"]
        demo_campaign_codes = ["GOM-HTX-TANPHU-01", "GOM-HTX-DAUHOI-90"]
        GroupBuyCampaign.objects.filter(code__in=demo_campaign_codes, orders__isnull=True).delete()
        RFQRequest.objects.filter(product__sku__in=demo_skus, converted_order__isnull=True).delete()
        for prod in Product.objects.filter(sku__in=demo_skus):
            if prod.order_items.exists() or prod.group_buys.exists() or prod.rfq_requests.exists():
                prod.is_active = False
                prod.save(update_fields=["is_active"])
            else:
                prod.delete()
        for ven in Vendor.objects.filter(code__in=["NCC-XANH", "NCC-PHUSA"]):
            if ven.products.exists() or ven.orders.exists():
                ven.is_approved = False
                ven.save(update_fields=["is_approved"])
            else:
                ven.delete()
        for cat in Category.objects.filter(code__in=["CAT-PHC", "CAT-NPK"]):
            if not cat.products.exists():
                cat.delete()

    @transaction.atomic
    def handle(self, *args, **options):
        data_dir = Path(options["data_dir"])
        cat_csv = data_dir / "DanhMuc.csv"
        ven_csv = data_dir / "NhaSanXuat.csv"
        prod_csv = data_dir / "SanPham.csv"
        for p in (cat_csv, ven_csv, prod_csv):
            if not p.exists():
                raise CommandError(f"Khong tim thay tep du lieu: {p}")

        core_users = self._ensure_core_accounts_and_coupons()
        if not options["keep_demo"]:
            self._clean_synthetic_demo_catalog()

        # 1. Import 12 Categories
        categories_by_name = {}
        with cat_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for idx, row in enumerate(csv.DictReader(f), start=1):
                name = row["name"].strip()
                desc = row["description"].strip()
                code = f"DM-{idx:02d}"
                slug = slugify(name) or code.lower()
                cat, _ = Category.objects.update_or_create(
                    code=code,
                    defaults={
                        "name": name,
                        "slug": slug,
                        "description": desc,
                        "meta_title": f"{name} giá sỉ trực tiếp nhà sản xuất | AgriLink",
                        "meta_description": desc[:290],
                    },
                )
                categories_by_name[name] = cat

        # 2. Import 17 Real Vendors + seller accounts
        vendors_by_name = {}
        vendor_short_by_name = {}
        with ven_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for idx, row in enumerate(csv.DictReader(f), start=1):
                name = row["name"].strip()
                mst = row["business_license"].strip()
                phone = row["phone"].strip()
                province = row["province"].strip()
                address = row["address"].strip()
                desc = row["description"].strip()

                username, short_label = VENDOR_USERNAMES.get(
                    mst, (f"seller_ncc_{idx:02d}", name.split()[-1])
                )
                owner, created = User.objects.update_or_create(
                    username=username,
                    defaults={
                        "email": f"{username}@agrilink.vn",
                        "first_name": short_label,
                        "last_name": "Nhà sản xuất",
                        "role": User.ROLE_SELLER,
                        "phone": phone,
                        "address": address,
                    },
                )
                if created or not owner.has_usable_password():
                    owner.set_password("Seller@123")
                    owner.save(update_fields=["password"])

                code = f"NSX-{idx:02d}"
                slug = slugify(short_label) or code.lower()
                vendor, _ = Vendor.objects.update_or_create(
                    code=code,
                    defaults={
                        "owner": owner,
                        "name": name,
                        "slug": slug,
                        "province": province,
                        "address": address,
                        "phone": phone,
                        "business_license": mst,
                        "description": desc,
                        "is_approved": True,
                    },
                )
                vendors_by_name[name] = vendor
                vendor_short_by_name[name] = short_label

        # 3. Import 75 Products + 225 PriceTiers + placeholder WebP images
        products_by_slug = {}
        generated_images = 0
        media_root = Path(settings.MEDIA_ROOT)

        with prod_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for idx, row in enumerate(csv.DictReader(f), start=1):
                name = row["name"].strip()
                cat_name = row["category"].strip()
                ven_name = row["vendor"].strip()
                weight = Decimal(row["bag_weight_kg"].strip())
                unit_label = row["unit_label"].strip()
                t1 = int(row["tier1_price"].strip())
                t2 = int(row["tier2_price"].strip())
                t3 = int(row["tier3_price"].strip())
                origin = row["origin"].strip()
                npk = row["npk_or_nutrient_info"].strip()
                desc = row["description"].strip()
                image_rel = row["image_url"].strip()

                if cat_name not in categories_by_name:
                    raise CommandError(f"Danh muc khong ton tai: {cat_name}")
                if ven_name not in vendors_by_name:
                    raise CommandError(f"Nha san xuat khong ton tai: {ven_name}")

                slug = Path(image_rel).stem if image_rel else (slugify(name) or f"sp-{idx:03d}")
                sku = f"AGL-{idx:03d}"
                shipping = 60000 if weight >= Decimal("20") else (40000 if weight >= Decimal("5") else 30000)
                stock = 200 + ((idx * 37) % 301)

                t1_fmt = f"{t1:,}".replace(",", ".")
                t3_fmt = f"{t3:,}".replace(",", ".")
                ship_fmt = f"{shipping:,}".replace(",", ".")

                product, _ = Product.objects.update_or_create(
                    sku=sku,
                    defaults={
                        "vendor": vendors_by_name[ven_name],
                        "category": categories_by_name[cat_name],
                        "name": name,
                        "slug": slug,
                        "bag_weight_kg": weight,
                        "unit_label": unit_label,
                        "origin": origin,
                        "npk_or_nutrient_info": npk,
                        "delivery_methods": f"Giao tận nơi ({ship_fmt}đ/đơn) hoặc tập kết HTX (15.000đ/hộ)",
                        "stock": stock,
                        "base_price": t1,
                        "shipping_fee_per_order": shipping,
                        "image_url": image_rel,
                        "image_alt": f"{name} ({unit_label}) - {vendor_short_by_name[ven_name]}",
                        "meta_title": f"{name} ({unit_label}) giá sỉ | AgriLink"[:160],
                        "meta_description": f"Mua {name} ({unit_label}) từ {t3_fmt}đ khi lấy từ 50 đơn vị (lẻ {t1_fmt}đ). {desc}"[:295],
                        "description": desc,
                        "is_active": True,
                    },
                )
                product.price_tiers.all().delete()
                for min_q, max_q, unit_p in [(1, 9, t1), (10, 49, t2), (50, None, t3)]:
                    PriceTier.objects.create(
                        product=product,
                        min_qty=min_q,
                        max_qty=max_q,
                        unit_price=unit_p,
                    )
                products_by_slug[slug] = product

                if not options["skip_images"] and image_rel:
                    img_path = media_root / image_rel
                    if options["overwrite_images"] or not img_path.exists():
                        _generate_packaging_webp(
                            img_path,
                            name=name,
                            category_name=cat_name,
                            vendor_short=vendor_short_by_name[ven_name],
                            unit_label=unit_label,
                            spec_line=npk,
                        )
                        generated_images += 1

        # 4. Seed realistic GroupBuy campaigns & RFQs on real products
        now = timezone.now()
        htx_tanphu = core_users["htx_tanphu"]
        buyer_an = core_users["buyer_an"]

        campaigns_spec = [
            (
                "GOM-HTX-DAUTRAU-01",
                "npk-dau-trau-20-20-15-te-50kg",
                "Đợt gom NPK Đầu Trâu 20-20-15+TE (50 kg) tại HTX Tân Phú",
                "gom-npk-dau-trau-20-20-15-htx-tan-phu",
                885000,
                15000,
                "Kho HTX Nông nghiệp Tân Phú, Thoại Sơn, An Giang",
                50,
                now + timedelta(days=7),
                "Đạt đủ 50 bao (2,5 tấn) giảm từ 950.000đ xuống 885.000đ/bao, giao 1 chuyến về kho HTX.",
                [(htx_tanphu, 30, False), (buyer_an, 15, False)],
            ),
            (
                "GOM-HTX-PHUMY-01",
                "huu-co-phu-my-organic-70-25kg",
                "Đợt gom Phân hữu cơ Phú Mỹ Organic 70 (25 kg) tại HTX Vị Thủy",
                "gom-phan-huu-co-phu-my-organic-70-htx-vi-thuy",
                280000,
                15000,
                "Kho tập kết HTX Vị Thủy, Hậu Giang",
                100,
                now + timedelta(days=6),
                "Đạt ngưỡng 100 bao sẽ mở xác nhận cho các hộ; phí giao tập kết chỉ 15.000đ/hộ.",
                [(htx_tanphu, 50, False), (buyer_an, 45, False)],
            ),
            (
                "GOM-HTX-GROBEST-01",
                "thuc-an-tom-grobest-advance-pro-25kg",
                "Đợt gom Thức ăn tôm Grobest Advance Pro (25 kg) tại Cái Nước",
                "gom-thuc-an-tom-grobest-advance-pro-cai-nuoc",
                780000,
                15000,
                "Kho Tổ hợp tác Nuôi tôm Cái Nước, Cà Mau",
                50,
                now + timedelta(days=5),
                "Gom 50 bao thức ăn tôm thẻ đạm 36% giúp tiết kiệm 80.000đ/bao so với giá lẻ.",
                [(htx_tanphu, 25, False), (buyer_an, 17, False)],
            ),
            (
                "GOM-HTX-CAMAU-90",
                "phan-huu-co-om-ca-mau-tech-25kg",
                "Đợt gom Phân hữu cơ OM Cà Mau Tech tại HTX Dầu Hơi (Demo hết hạn 90/100)",
                "gom-phan-huu-co-om-ca-mau-htx-dau-hoi-90",
                295000,
                15000,
                "Sân kho HTX Dầu Hơi, Cao Lãnh, Đồng Tháp",
                100,
                now - timedelta(hours=2),
                "Đợt mẫu đã quá hạn ở mức 90/100 bao để kiểm thử đóng hết hạn không phát sinh đơn hàng.",
                [(htx_tanphu, 50, True), (buyer_an, 40, True)],
            ),
        ]

        for code, p_slug, title, slug, g_price, fee, pickup, threshold, deadline, desc, parts in campaigns_spec:
            prod = products_by_slug.get(p_slug)
            if not prod:
                continue
            camp, _ = GroupBuyCampaign.objects.update_or_create(
                code=code,
                defaults={
                    "vendor": prod.vendor,
                    "product": prod,
                    "title": title,
                    "slug": slug,
                    "group_unit_price": g_price,
                    "shipping_fee_per_household": fee,
                    "pickup_point": pickup,
                    "min_threshold_qty": threshold,
                    "deadline": deadline,
                    "status": GroupBuyCampaign.STATUS_OPEN,
                    "description": desc,
                },
            )
            for buyer, qty, confirmed in parts:
                GroupBuyParticipation.objects.update_or_create(
                    campaign=camp,
                    buyer=buyer,
                    defaults={
                        "registered_qty": qty,
                        "confirmed_qty": qty if confirmed else 0,
                        "is_confirmed": confirmed,
                        "confirmed_at": (now - timedelta(hours=4)) if confirmed else None,
                    },
                )

        # Realistic RFQs for HTX (quoted + requested)
        p_dautrau = products_by_slug.get("npk-dau-trau-20-20-15-te-50kg")
        if p_dautrau:
            RFQRequest.objects.update_or_create(
                rfq_code="RFQ-HTX-DT01",
                defaults={
                    "buyer": htx_tanphu,
                    "vendor": p_dautrau.vendor,
                    "product": p_dautrau,
                    "quantity": 100,
                    "delivery_location": "Kho HTX Nông nghiệp Tân Phú, Thoại Sơn, An Giang",
                    "desired_delivery_date": (now + timedelta(days=10)).date(),
                    "buyer_note": "Cần giao 5 tấn (100 bao 50 kg) nguyên xe trước vụ Đông Xuân.",
                    "status": RFQRequest.STATUS_QUOTED,
                    "quoted_unit_price": 880000,
                    "quoted_shipping_fee": 450000,
                    "quote_valid_until": (now + timedelta(days=5)).date(),
                    "vendor_note": "Giá xuất kho nhà máy Bình Điền Long An cho lô 5 tấn, giao tận kho HTX.",
                },
            )

        p_vietthang = products_by_slug.get("thuc-an-ca-tra-viet-thang-vt5-25kg")
        if p_vietthang:
            RFQRequest.objects.update_or_create(
                rfq_code="RFQ-HTX-VT02",
                defaults={
                    "buyer": htx_tanphu,
                    "vendor": p_vietthang.vendor,
                    "product": p_vietthang,
                    "quantity": 120,
                    "delivery_location": "Bến kho HTX Thủy sản Thoại Sơn, An Giang",
                    "desired_delivery_date": (now + timedelta(days=8)).date(),
                    "buyer_note": "Đặt 3 tấn cám cá tra VT5 giao theo chuyến tuần tới.",
                    "status": RFQRequest.STATUS_REQUESTED,
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Da nap bo du lieu AgriLink thanh cong: "
                f"{Category.objects.count()} danh muc, "
                f"{Vendor.objects.filter(is_approved=True).count()} nha san xuat, "
                f"{Product.objects.filter(is_active=True).count()} san pham, "
                f"{PriceTier.objects.count()} bac gia, "
                f"{GroupBuyCampaign.objects.count()} dot gom "
                f"(sinh moi {generated_images} anh .webp)."
            )
        )
