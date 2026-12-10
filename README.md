# AgriLink — Sàn Giao Dịch Vật Tư Nông Nghiệp (Django + PostgreSQL + Bootstrap 5)

Dự án đồ án thương mại điện tử **AgriLink** kết nối trực tiếp nhà sản xuất vật tư nông nghiệp với hộ nông dân, trang trại và hợp tác xã (HTX), tập trung vào phân bón đóng bao 25 kg với 3 nghiệp vụ đặc trưng:
1. **Giá sỉ theo bậc số lượng** (1–9 bao, 10–49 bao, từ 50 bao) đồng bộ giữa Django và JavaScript.
2. **Gom đơn mua chung tại HTX** (đạt ngưỡng tối thiểu 100 bao mới mở xác nhận và chốt tạo đơn tập trung, xử lý hết hạn không tạo khoản thu).
3. **Yêu cầu báo giá (RFQ)** cho HTX / đơn hàng lớn.

## Cài đặt & Chạy nhanh

### 1. Chạy với SQLite mặc định (máy cục bộ chưa bật PostgreSQL)
```powershell
cd AgriLink-main
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py import_catalog   # Nạp bộ dữ liệu thực tế: 12 danh mục, 17 nhà sản xuất, 75 sản phẩm + 75 ảnh .webp
# Hoặc chạy .\ .venv\Scripts\python.exe manage.py seed_demo nếu chỉ cần bộ 4 sản phẩm mẫu M02
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py runserver
```

### 2. Chạy với PostgreSQL 16 (Docker Compose)
```powershell
docker compose up -d
copy .env.example .env
# Sửa DB_ENGINE=postgres trong .env
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py runserver
```

## Tài khoản thử nghiệm (từ `seed_demo`)
| Vai trò | Tên đăng nhập | Mật khẩu | Ghi chú |
|---|---|---|---|
| Quản trị sàn | `admin` | `Admin@123` | Duyệt gian hàng, quản lý danh mục, đối soát thanh toán |
| Nhà bán A | `seller_xanh` | `Seller@123` | Gian hàng `NCC-XANH` (Phân hữu cơ Xanh Miền Tây) |
| Nhà bán B | `seller_phusa` | `Seller@123` | Gian hàng `NCC-PHUSA` (Vật tư Sinh học Phù Sa) |
| Người mua 1 | `buyer_an` | `Buyer@123` | Hộ nông dân Nguyễn Văn An |
| Người mua 2 | `buyer_binh` | `Buyer@123` | Hộ nông dân Trần Thị Bình (chưa góp vào đợt 95/100) |
| Hợp tác xã | `htx_tanphu` | `Buyer@123` | HTX Nông nghiệp Tân Phú (B2B + RFQ) |

## Tài liệu đối chiếu & bảo vệ (M15)
Xem chi tiết sơ đồ dữ liệu, luồng giao dịch, bảng kiểm soát rủi ro và đối chiếu Chương 2–8 tại [docs/bao_cao_ky_thuat_va_minh_chung.md](docs/bao_cao_ky_thuat_va_minh_chung.md).
