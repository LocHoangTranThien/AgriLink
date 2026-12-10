# Báo cáo Kỹ thuật & Minh chứng Môn học — AgriLink (M15)

## 1. Kiến trúc ứng dụng & Sơ đồ dữ liệu (ERD)

Hệ thống chia 5 ứng dụng Django theo đúng miền nghiệp vụ:
- `accounts`: `User` (mở rộng `AbstractUser` với `role`: `buyer`/`seller`/`admin` và `buyer_type`: `household`/`farm`/`coop`).
- `catalog`: `Category`, `Vendor` (cờ `is_approved`), `Product` (`bag_weight_kg`, `stock`, `origin`, SEO metadata), `PriceTier` (`min_qty`, `max_qty`, `unit_price`), và hàm tính giá dùng chung `catalog.pricing.calculate_tier_pricing`.
- `orders`: `Cart`, `CartItem`, `Coupon`, `Order` (tách `order_status` và `payment_status`, lưu `idempotency_key`), `OrderItem` (snapshot `unit_price`), `PaymentTransaction` (khóa lặp `callback_event_id`), `Complaint`, `RFQRequest`.
- `groupbuy`: `GroupBuyCampaign` (`min_threshold_qty`, `group_unit_price`, `pickup_point`, `deadline`, `status`), `GroupBuyParticipation` (`UniqueConstraint(campaign, buyer)`, tách `registered_qty` và `confirmed_qty`).
- `pages`: Trang chủ, trang hướng dẫn SEO `/huong-dan-mua-chung-htx/`, trang chính sách & khiếu nại `/chinh-sach/`, và lệnh nạp dữ liệu idempotent `seed_demo`.

```mermaid
erDiagram
    User ||--o| Vendor : owns
    User ||--o| Cart : has
    User ||--o{ Order : places
    User ||--o{ GroupBuyParticipation : joins
    Vendor ||--o{ Product : sells
    Vendor ||--o{ Order : receives
    Category ||--o{ Product : groups
    Product ||--o{ PriceTier : defines
    Order ||--o{ OrderItem : contains
    Order ||--o{ PaymentTransaction : logs
    Order ||--o{ Complaint : references
    GroupBuyCampaign ||--o{ GroupBuyParticipation : tracks
    GroupBuyCampaign ||--o{ Order : generates
```

## 2. Luồng giao dịch an toàn & Kiểm soát rủi ro

```mermaid
flowchart LR
    Cart["Giỏ hàng đa gian hàng"] --> Lock["transaction.atomic + select_for_update()"]
    Lock --> CheckStock{"Đủ tồn kho & đúng idempotency?"}
    CheckStock -- "Không" --> Reject["Báo lỗi tồn kho / Bỏ qua đặt lặp"]
    CheckStock -- "Có" --> Split["Tách đơn theo từng Vendor + Lưu giá snapshot"]
    Split --> PayMode{"COD hay Chuyển khoản?"}
    PayMode -- "COD" --> COD["payment_status = unpaid"]
    PayMode -- "Chuyển khoản thử" --> Recon["Đối soát mã + số tiền + callback_event_id"]
```

| Rủi ro | Biện pháp kỹ thuật đã cài đặt |
|---|---|
| Đặt vượt tồn kho hoặc bấm đặt hai lần | Khóa dòng `Product` bằng `select_for_update()` trong `transaction.atomic()` và `UniqueConstraint(idempotency_key, vendor)`. |
| Thay đổi bảng giá sau khi khách đặt | `OrderItem.unit_price` lưu snapshot đơn giá tại thời điểm chốt đơn. |
| Thông báo thanh toán lặp hoặc sai tiền | `PaymentTransaction.callback_event_id` duy nhất chống ghi trùng; sai số tiền chuyển sang `mismatched` chờ quản trị viên kiểm tra. |
| Đợt gom sửa số bao tạo nhiều dòng | `UniqueConstraint(campaign, buyer)` trong `GroupBuyParticipation` cập nhật 3 -> 5 bao trên cùng một bản ghi. |
| Đợt gom hết hạn ở 90/100 bao | `close_campaign` chuyển `closed_expired`, không sinh `Order` và không phát sinh khoản thu. |
| Truy cập chéo giữa shop A/B hoặc khách A/B | Kiểm tra quyền sở hữu ở View (`PermissionDenied` -> HTTP 403 / `get_object_or_404` theo `vendor`). |

## 3. Đối chiếu Chương 2 – Chương 8

- **Chương 2 (Mô hình kinh doanh B2B/B2C Marketplace)**: Hai gian hàng độc lập (`NCC-XANH`, `NCC-PHUSA`), hoa hồng 3% ghi nhận theo từng `Order`, phân tách vai trò nhà sản xuất – HTX/hộ nông dân – sàn.
- **Chương 3 (Bối cảnh Việt Nam, hiệu quả & quản trị)**: So sánh tổng chi phí giao tận nơi (60.000đ/đơn) vs tập trung HTX (15.000đ/hộ), công bố nguồn gốc, chi phí thực trả mỗi bao (`cost_per_bag`), trang 4 nhóm chính sách & khiếu nại theo mã đơn.
- **Chương 4 (Thanh toán điện tử)**: Tách `order_status` và `payment_status`; bàn đối soát thử `/don-hang/thanh-toan-thu/` chạy đủ 3 ca (khớp, sai tiền, lặp callback).
- **Chương 5 (Thiết kế gian hàng & hành trình mua)**: Trang sản phẩm hiển thị đủ bao nặng 25 kg, nhà sản xuất, bậc giá, phí giao dự kiến trước xác nhận, nút chọn nhanh `9/10/49/50` bao và xem lại đơn theo mã.
- **Chương 6 (SEO — 9 truy vấn theo 3 ý định)**:
  1. *So sánh nguồn hàng*: `phân hữu cơ đóng bao`, `phân hữu cơ giá sỉ`, `mua phân hữu cơ bao 25 kg` -> `/san-pham/?danh_muc=phan-huu-co` & `/san-pham/so-sanh/`.
  2. *Kiểm tra sản phẩm cụ thể*: `[tên] 25 kg giá bao nhiêu`, `[tên] giá sỉ 10 bao`, `mua [tên] 25 kg` -> `/san-pham/<slug>/`.
  3. *Hiểu cách mua chung*: `mua chung phân bón tại HTX thế nào`, `gom đơn phân bón nhận ở đâu`, `mua chung thiếu số lượng thì sao` -> `/huong-dan-mua-chung-htx/` liên kết thẳng tới đợt `GOM-HTX-TANPHU-01`.
- **Chương 7 (Thương mại di động)**: Giao diện Bootstrap responsive ưu tiên khối thông tin đợt gom (giá nhóm, số bao còn thiếu, hạn chốt, điểm nhận, nút tham gia cỡ lớn) trên màn hình điện thoại.
- **Chương 8 (Bảo mật)**: Mật khẩu băm mặc định của Django, CSRF protection trên toàn bộ form `POST`, kiểm tra phân quyền và giá/tồn kho phía máy chủ.

## 4. Bộ dữ liệu chuẩn 3 bảng & Minh bạch nguồn dữ liệu

Ngoài bộ dữ liệu tối thiểu M02 (`seed_demo` gồm 2 gian hàng, 4 sản phẩm phục vụ bộ kiểm thử đơn vị), hệ thống hỗ trợ lệnh nạp chuẩn `python manage.py import_catalog` (idempotent) từ 3 tệp CSV UTF-8 BOM trong thư mục `data/`:
- `data/DanhMuc.csv`: **12 danh mục** phủ 3 trụ cột Trồng trọt (6), Chăn nuôi (3) và Thủy sản (3).
- `data/NhaSanXuat.csv`: **17 doanh nghiệp sản xuất có thật tại Việt Nam** (đã đối chiếu 17/17 mã số thuế 10 số, kèm cột `website_url` và `source_url`).
- `data/SanPham.csv`: **75 sản phẩm thực tế** đa quy cách (`0,005 kg` gói 5 g đến `50 kg` bao 50 kg, lưu bằng `DecimalField(max_digits=8, decimal_places=3)`), kèm 225 bậc giá sỉ giảm dần nghiêm ngặt (`tier1_price > tier2_price > tier3_price > 0`), cột `source_url` và `price_basis`.

**Minh bạch học thuật:** Thông tin pháp lý doanh nghiệp và chỉ tiêu kỹ thuật được tham chiếu từ nguồn công khai của các hãng; đơn giá 3 bậc sỉ, tồn kho, mã QR chuyển khoản và ảnh bao bì `.webp` (gắn nhãn `HÌNH MINH HỌA`) là dữ liệu mô phỏng học thuật phục vụ kiểm thử nghiệp vụ đồ án. Xem chi tiết bảng đối chiếu 17 nguồn MST & quy tắc chiết khấu tại [data/NGUON_DU_LIEU.md](../data/NGUON_DU_LIEU.md).

## 5. Kịch bản chạy Demo bảo vệ (2 vai trò)

1. **Chạy lại dữ liệu sạch**: `python manage.py seed_demo` (idempotent).
2. **Luồng mua trực tiếp giá sỉ**: Đăng nhập `buyer_an` -> mở `Phân hữu cơ vi sinh Xanh Miệt Vườn` -> bấm `9 bao` (2.700.000đ) sang `10 bao` (2.850.000đ) -> thêm vào giỏ cùng 1 sản phẩm của `Phù Sa` -> checkout COD -> kiểm tra tách thành 2 đơn và trạng thái tiền `Chưa thu tiền`.
3. **Luồng gom đơn HTX**: Đăng nhập `buyer_binh` -> đi từ `/huong-dan-mua-chung-htx/` vào `GOM-HTX-TANPHU-01` (đang 95/100) -> đăng ký `3` bao rồi sửa thành `5` bao -> đạt 100/100 mở xác nhận -> các hộ xác nhận -> đăng nhập `seller_xanh` chốt đợt tạo đơn HTX.
4. **Luồng kiểm thử đối soát & quyền**: Vào `/don-hang/thanh-toan-thu/` thử 3 ca thanh toán; đăng nhập `seller_phusa` mở mã đơn của `seller_xanh` để chứng minh bị chặn 403.
