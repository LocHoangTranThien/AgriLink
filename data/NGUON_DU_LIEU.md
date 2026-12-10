# Minh Bạch Nguồn Dữ Liệu & Phương Pháp Tổng Hợp — AgriLink

Tài liệu này mô tả rõ **nguồn gốc, phương pháp tổng hợp, kiểm định và giới hạn sử dụng** của bộ dữ liệu 3 bảng trong thư mục `data/` (`DanhMuc.csv`, `NhaSanXuat.csv`, `SanPham.csv` — gồm **12 danh mục · 17 nhà sản xuất · 75 sản phẩm · 225 bậc giá sỉ**) phục vụ đồ án môn Thương mại Điện tử **AgriLink**.

---

## 1. Phân tách 3 lớp dữ liệu (Minh bạch học thuật)

Bộ dữ liệu được tổng hợp có hỗ trợ công cụ nghiên cứu AI từ các nguồn công khai giai đoạn 2025–2026, sau đó được **đối chiếu thủ công mã số thuế (17/17 doanh nghiệp)** và **kiểm định tự động bằng kịch bản toàn vẹn dữ liệu** (100% khớp khóa ngoại, định dạng MST 10 số, SĐT hợp lệ, quy luật giảm dần của 3 bậc giá sỉ):

1. **Lớp thông tin pháp lý doanh nghiệp (17 nhà sản xuất):**
   - Tên công ty, mã số thuế 10 chữ số (`business_license`), tỉnh/thành và địa chỉ trụ sở được đối chiếu trực tiếp qua Cổng tra cứu MST công khai (`masothue.com`, `thuvienphapluat.vn`) và website chính thức của doanh nghiệp.
   - Đã hiệu chỉnh trụ sở đăng ký thuế của **Công ty TNHH De Heus** (`3701091716`) về KCN Hòa Phú, Tỉnh Vĩnh Long cho khớp hồ sơ đăng ký thuế.
2. **Lớp thông số kỹ thuật & quy cách đóng gói (75 sản phẩm):**
   - Tên sản phẩm, quy cách bao/gói/chai/can/hũ/lon (`0,005 kg` đến `50 kg`) và chỉ tiêu dinh dưỡng cơ bản được tham chiếu từ danh mục công bố công khai của các nhà sản xuất.
3. **Lớp giá bán 3 bậc sỉ, tồn kho & hình bao bì (Dữ liệu mô phỏng học thuật):**
   - **Đơn giá Bậc 1 (1–9 đơn vị):** Tham chiếu mặt bằng giá đại lý/TMĐT công khai giai đoạn 2025–2026, mang tính tham khảo cho môi trường đồ án, không phải báo giá niêm yết ràng buộc của doanh nghiệp.
   - **Đơn giá Bậc 2 (10–49) & Bậc 3 (≥50):** Mô hình hóa theo **quy tắc chiết khấu theo biên lợi nhuận ngành hàng** (làm tròn bước 1.000đ hoặc 500đ với mã dưới 50.000đ):
     - Phân bón vô cơ (NPK, Urê, Lân, Kali): `−3%` (Bậc 2) / `−6%` (Bậc 3).
     - Thức ăn gia súc, gia cầm, tôm, cá: `−4%` (Bậc 2) / `−8%` (Bậc 3).
     - Phân hữu cơ, vôi cải tạo, hạt giống lúa/ngô/rau màu: `−5%` (Bậc 2) / `−10%` (Bậc 3).
     - Phân bón lá, chế phẩm vi sinh, premix, xử lý ao nuôi: `−7%` (Bậc 2) / `−14%` (Bậc 3).
   - **Tồn kho, đơn hàng mẫu, mã QR thanh toán và ảnh `.webp`:** Là dữ liệu mô phỏng cho kiểm thử nghiệp vụ (khóa tồn kho, tách đơn đa gian hàng, gom đơn HTX, đối soát callback). Ảnh sản phẩm trong `media/products/` được gắn nhãn rõ `HÌNH MINH HỌA · AGRILINK`.

---

## 2. Bảng truy xuất nguồn 17 nhà sản xuất (Đã đối chiếu MST)

| # | Tên doanh nghiệp | MST (10 số) | Trụ sở đăng ký | Website chính hãng | Nguồn tra cứu MST |
|---|---|---|---|---|---|
| 1 | Công ty Cổ phần Phân bón Bình Điền | `0302975517` | TP. Hồ Chí Minh | https://binhdien.com/ | https://masothue.com/0302975517-cong-ty-co-phan-phan-bon-binh-dien |
| 2 | Công ty Cổ phần Phân bón Dầu khí Cà Mau | `2001012298` | Cà Mau | https://www.pvcfc.com.vn/ | https://thuvienphapluat.vn/ma-so-thue/cong-ty-co-phan-phan-bon-dau-khi-ca-mau-mst-2001012298.html |
| 3 | Tổng Công ty Phân bón và Hóa chất Dầu khí - CTCP | `0303165480` | TP. Hồ Chí Minh | https://dpm.vn/ | https://thuvienphapluat.vn/ma-so-thue/tong-cong-ty-phan-bon-va-hoa-chat-dau-khi--ctcp-mst-0303165480.html |
| 4 | Công ty Cổ phần Tập đoàn Quế Lâm | `0303126788` | TP. Hồ Chí Minh | https://quelamgroup.com.vn/ | https://masothue.com/0303126788-cong-ty-co-phan-tap-doan-que-lam |
| 5 | Công ty Cổ phần Supe Phốt phát và Hóa chất Lâm Thao | `2600108471` | Phú Thọ | https://supelamthao.vn/ | https://masothue.com/2600108471-cong-ty-co-phan-supe-phot-phat-va-hoa-chat-lam-thao |
| 6 | Công ty TNHH Điền Trang | `0304213842` | TP. Hồ Chí Minh | https://phanbondientrang.vn/ | https://masothue.com/0304213842-cong-ty-tnhh-dien-trang |
| 7 | Công ty Cổ phần Tập đoàn Giống cây trồng Việt Nam (Vinaseed) | `0101449271` | Hà Nội | https://vinaseed.com.vn/ | https://masothue.com/0101449271-cong-ty-co-phan-tap-doan-giong-cay-trong-viet-nam |
| 8 | Công ty Cổ phần Giống cây trồng Miền Nam (SSC) | `0302634683` | TP. Hồ Chí Minh | https://ssc.com.vn/ | https://masothue.com/0302634683-cong-ty-co-phan-giong-cay-trong-mien-nam |
| 9 | Công ty TNHH East-West Seed (Hai Mũi Tên Đỏ) | `3701843814` | Bình Dương | https://vi.eastwestseed.com/ | https://masothue.com/3701843814-cong-ty-tnhh-east-west-seed-hai-mui-ten-do |
| 10 | Công ty Cổ phần Chăn nuôi C.P. Việt Nam | `3600224423` | Đồng Nai | https://www.cp.com.vn/ | https://masothue.com/3600224423-cong-ty-co-phan-chan-nuoi-c-p-viet-nam |
| 11 | Công ty Cổ phần GreenFeed Việt Nam | `1100598642` | Tây Ninh | https://www.greenfeed.com.vn/ | https://masothue.com/1100598642-cong-ty-co-phan-greenfeed-viet-nam |
| 12 | Công ty TNHH De Heus | `3701091716` | Vĩnh Long | https://www.deheus.com.vn/ | https://masothue.com/3701091716-cong-ty-tnhh-de-heus |
| 13 | Công ty TNHH Cargill Việt Nam | `3600233178` | Đồng Nai | https://www.cargill.com.vn/ | https://masothue.com/3600233178-cong-ty-tnhh-cargill-viet-nam |
| 14 | Công ty TNHH Grobest Industrial (Việt Nam) | `3600456424` | Đồng Nai | https://www.grobest.com.vn/ | https://masothue.com/3600456424-cong-ty-tnhh-grobest-industrial-viet-nam |
| 15 | Công ty Cổ phần Thức ăn Chăn nuôi Việt Thắng | `1400437290` | Đồng Tháp | https://vietthangfeed.com.vn/ | https://masothue.com/1400437290-cong-ty-co-phan-thuc-an-chan-nuoi-viet-thang |
| 16 | Công ty Cổ phần Sản xuất Kinh doanh Vật tư và Thuốc Thú y (Vemedim) | `1800155195` | Cần Thơ | https://vemedim.com/ | https://masothue.com/1800155195-cong-ty-co-phan-san-xuat-kinh-doanh-vat-tu-va-thuoc-thu-y |
| 17 | Công ty TNHH Khoáng sản Đá Vôi Hà Nam | `0108800192` | Ninh Bình | https://khoangsanhanam.vn/ | https://masothue.com/0108800192-cong-ty-tnhh-khoang-san-da-voi-ha-nam |

---

## 3. Tuyên bố phạm vi sử dụng (Disclaimer)

- Hệ thống **AgriLink** là **sản phẩm đồ án học thuật**, không phải sàn giao dịch thương mại chính thức và không đại diện cho bất kỳ doanh nghiệp nào trong danh sách trên.
- Toàn bộ giao dịch đặt hàng, thanh toán chuyển khoản/QR, tồn kho và mức chiết khấu chỉ dùng cho mục đích mô phỏng và kiểm thử kỹ thuật.
