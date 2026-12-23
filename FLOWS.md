# Tài liệu Luồng Hoạt Động Hệ Thống (System & Backend Flows) — BlueIsland Coffee

Tài liệu này mô tả đầy đủ kiến trúc Backend (`xdat310/blueisland_be`), cơ sở dữ liệu MySQL, vòng đời xử lý request và toàn bộ luồng nghiệp vụ giữa Frontend (`xdat310/blueisland-fe`) và Backend.

---

## 1. Kiến trúc tổng quan & Triển khai

### 1.1. Kiến trúc hệ thống
- **Frontend (`xdat310/blueisland-fe`):** HTML/CSS/JS tĩnh gồm 4 trang chính:
  - `index.html`: Trang chủ giới thiệu quán, trạng thái mở/đóng cửa thời gian thực, thông tin liên hệ đồng bộ từ `/api/settings`, thực đơn nổi bật.
  - `customer.html`: Trang đặt món (Tại quán / Mang đi), đếm ngược cận giờ đóng cửa, thanh toán VietQR động, theo dõi đơn và lịch sử đơn cho **cả khách đăng nhập lẫn khách vãng lai**.
  - `staff.html`: Trang POS tạo đơn tại quầy, xử lý hàng chờ, xác nhận chuyển khoản VietQR và chốt ca làm việc.
  - `admin.html`: Trang quản trị toàn bộ hệ thống (Thực đơn, Topping, Đơn hàng, Nhân sự & lương giờ, Lịch sử ca theo tháng, Thống kê doanh thu, Cài đặt quán & tài khoản ngân hàng VietQR).
- **Backend (`xdat310/blueisland_be`):** FastAPI (Python 3.12) + SQLAlchemy ORM + Pydantic v2, cung cấp REST API `/api/*`, xác thực JWT (`HS256`) và phân quyền theo vai trò (`customer`, `staff`, `admin`).
- **Cơ sở dữ liệu:** MySQL 8.0 (local) / Aiven MySQL Cloud có bật SSL/TLS (production).
- **Mô hình triển khai (Production):**
  ```
  Trình duyệt ──► Render Static Site (blueisland-fe.onrender.com)
                     │  Rewrite /api/*
                     ▼
                  Render Web Service (blueisland-be-3.onrender.com · FastAPI, TZ=Asia/Ho_Chi_Minh)
                     │  PyMySQL + SSL/TLS
                     ▼
                  Aiven MySQL Cloud (9 bảng dữ liệu)
  ```

### 1.2. Cấu trúc các module trong Backend (`blueisland_be/app/`)

| File | Vai trò chính |
|---|---|
| `app/config.py` | Đọc biến môi trường / `.env` (`DATABASE_URL`, `MYSQL_*`, `SECRET_KEY`, `access_token_expire_minutes = 10080` = 7 ngày); tự chuyển `mysql://` → `mysql+pymysql://`, thêm `charset=utf8mb4` và tự bật SSL khi kết nối Aiven Cloud (hoặc fallback SQLite nếu chạy Render mà chưa cấu hình DB). |
| `app/database.py` | Tạo SQLAlchemy `engine` (`pool_pre_ping=True`, `pool_recycle=1800`, TLS `ssl` context cho MySQL cloud), `SessionLocal` và dependency `get_db()` tự mở/đóng phiên DB cho mỗi request. |
| `app/models.py` | Định nghĩa **9 bảng MySQL**: `users`, `categories`, `products`, `toppings`, `orders`, `order_items`, `staff_shifts`, `store_settings`, `reviews`. |
| `app/schemas.py` | Kiểm tra & chuẩn hóa dữ liệu vào/ra bằng Pydantic (`LoginInput`, `ProductInput`, `OrderInput`, `OrderLineInput`, `StatusInput`, `TokenOut`, `UserOut`...). |
| `app/security.py` | Băm/kiểm tra mật khẩu bằng **bcrypt**, tạo/giải mã **JWT HS256**, và các lớp bảo vệ phân quyền: `optional_current_user`, `current_user`, `require_staff`, `require_admin`. |
| `app/seed.py` | Khởi tạo dữ liệu mẫu khi DB trống (tài khoản `admin` / `staff`, danh mục, thực đơn, topping, `store_settings` mặc định) — không ghi đè dữ liệu hiện có. |
| `app/main.py` | Khởi tạo FastAPI, CORS middleware, sự kiện `startup`, toàn bộ endpoint `/api/*` và mount thư mục FE tĩnh khi chạy local. |

### 1.3. Luồng khởi động Backend (`@app.on_event("startup")`)
1. Đọc cấu hình từ `config.py` và khởi tạo connection pool tới MySQL (`database.py`).
2. Gọi `Base.metadata.create_all(bind=engine)` để tự động tạo 9 bảng nếu chưa tồn tại.
3. Gọi `seed_database(db)` để nạp dữ liệu khởi tạo nếu bảng đang trống.
4. Nếu chạy local và phát hiện thư mục Frontend (`BlueIsland fe`), tự mount static files tại `/` (đặt cuối file để mọi route `/api/*` luôn được ưu tiên).

---

## 2. Vòng đời xử lý một Request API

```mermaid
flowchart TD
    A["Client gửi HTTP Request (/api/*)"] --> B["CORS Middleware (main.py)"]
    B --> C["FastAPI Router + Pydantic Validation (schemas.py)"]
    C -- "Sai định dạng / số lượng <= 0 / giảm giá âm" --> C1["Trả HTTP 422 Unprocessable Entity"]
    C -- "Hợp lệ" --> D["Dependency Injection: get_db() mở Session MySQL"]
    D --> E["Security Guard / RBAC (security.py)"]
    E -- "Thiếu / sai / hết hạn JWT hoặc tài khoản bị khoá" --> E1["Trả HTTP 401 Unauthorized"]
    E -- "Sai vai trò (vd: Customer gọi API Staff/Admin)" --> E2["Trả HTTP 403 Forbidden"]
    E -- "Đủ quyền" --> F["Xử lý nghiệp vụ + Truy vấn/Cập nhật MySQL"]
    F -- "Vi phạm nghiệp vụ (đóng cửa, thiếu tiền, trùng, không tồn tại)" --> F1["Trả HTTP 400 / 404 / 409"]
    F -- "Thành công" --> G["db.commit() + Trả JSON Response (200 / 201)"]
    G --> H["finally: db.close() giải phóng kết nối"]
```

---

## 3. Luồng Xác thực & Phân quyền (Auth & RBAC)

### 3.1. Các API xác thực
1. **Đăng ký tài khoản khách hàng (`POST /api/auth/register`)**
   - Yêu cầu `full_name`, `username` (hoặc lấy từ `email`), `password` (tối thiểu 6 ký tự; tối đa 72 byte UTF-8 theo giới hạn `bcrypt`).
   - Kiểm tra trùng `username` và `email` → trùng trả `409 Conflict`.
   - Băm mật khẩu bằng `bcrypt`, tạo user với `role = "customer"`, `is_active = True`, trả về JWT (`201 Created`).
2. **Đăng nhập (`POST /api/auth/login`)**
   - Hỗ trợ đăng nhập bằng **3 định danh**: `username`, `email`, hoặc mã nhân viên `employee_code` (ví dụ `BI-001`).
   - Kiểm tra tài khoản tồn tại, đang hoạt động (`is_active == True`) và khớp mật khẩu `bcrypt`; sai trả `401`.
   - Tạo JWT (`HS256`, hạn **7 ngày** = `10080` phút) chứa `sub = user.id`, `role = user.role`, `exp`. Trả về token kèm `role`, `isStaff`, `staffProfile`, `user`.
3. **Kiểm tra phiên đăng nhập (`GET /api/auth/me`)**
   - Bắt buộc gửi `Authorization: Bearer <token>`. Giải mã JWT và kiểm tra lại `user.is_active` trong DB (nếu Admin vừa khoá tài khoản, token cũ bị từ chối `401` ngay lập tức).

### 3.2. Các mức phân quyền (RBAC Guards trong `security.py`)

| Mức bảo vệ | Dependency | Đối tượng được phép | Mã lỗi khi từ chối |
|---|---|---|---|
| **Public** | Không có | Tất cả (kể cả chưa đăng nhập) | — |
| **Optional Auth** | `optional_current_user` | Cả khách vãng lai (`user = None`) lẫn người đã đăng nhập (`customer`/`staff`/`admin`) | Không chặn; nếu token hợp lệ sẽ gắn `user` |
| **Authenticated** | `current_user` | Người dùng đã đăng nhập & `is_active = True` | `401 Unauthorized` |
| **Staff+** | `require_staff` | `staff` và `admin` | `401` (chưa đăng nhập) / `403` (là `customer`) |
| **Admin Only** | `require_admin` | Chỉ `admin` | `401` (chưa đăng nhập) / `403` (là `staff` hoặc `customer`) |

---

## 4. Luồng Giờ Mở Cửa, 30 Phút Cận Đóng Cửa & Tạm Ngừng Nhận Đơn

Áp dụng cho **cả Khách đăng nhập và Khách vãng lai** (không chặn nhân viên tạo đơn POS tại quầy).

1. **Tính trạng thái theo thời gian thực (`GET /api/settings` → `_store_open_status()`)**
   - Sử dụng múi giờ Việt Nam **GMT+7 (`VN_TZ`)** độc lập với múi giờ máy chủ.
   - Tự động chọn khung giờ theo ngày thực tế mà Admin đã cấu hình:
     - **Thứ 2 – Thứ 7:** `open_hours` (ví dụ `07:00 - 22:00`).
     - **Chủ nhật:** `sunday_hours` (ví dụ `08:00 - 22:30`).
   - Trả về đầy đủ thông tin đồng bộ đồng hồ cho Frontend: `isStoreOpen`, `isPaused`, `isNearClose`, `remainingSeconds`, `nearCloseMinutes` (`30`), `canOrderDineIn`, `canOrderTakeaway`, `todayHours`, `isSunday`, `serverTimeMs`, `openAtMs`, `closeAtMs`, `closedReason`, `takeawayClosedReason`.
2. **4 trạng thái xử lý trên Frontend (`customer.js`) & chặn song song trên Backend (`POST /api/orders`):**

| Trạng thái thời gian | Tại quán (`dine-in`) | Mang đi (`takeaway`) |
|---|---|---|
| **1. Đang mở bình thường** (còn `> 30 phút`) | Mở bình thường, không hiện cảnh báo. | Mở bình thường, không hiện cảnh báo. |
| **2. Cận giờ đóng cửa** (còn `≤ 30 phút`) | Hiện banner vàng **đếm ngược thời gian thực từng giây**: *"Quán đang sắp đến giờ đóng cửa. Còn lại X phút YY giây"* — **vẫn cho đặt món**. | Hiện banner đỏ: *"Hiện quán không nhận đơn online"* — **khóa nút đặt món & BE trả `400`**. |
| **3. Hết giờ / Ngoài giờ mở cửa** (đếm ngược về `0`) | Tự chuyển banner đỏ: *"Quán hiện đã đóng cửa. Vui lòng quay lại sau!"* — **khóa nút & BE trả `400`**. | Tự chuyển banner đỏ: *"Quán hiện đã đóng cửa. Vui lòng quay lại sau!"* — **khóa nút & BE trả `400`**. |
| **4. Admin tắt công tắc nhận đơn online** (`isAcceptingOrders = false`) | Khóa ngay lập tức & BE trả `400`. | Khóa ngay lập tức & BE trả `400`. |

- Frontend tự tính độ lệch đồng hồ `serverClockOffsetMs = serverTimeMs - Date.now()`, cập nhật đếm ngược mỗi **1 giây** và đồng bộ lại `/api/settings` mỗi **60 giây**. Khi đếm ngược về `0`, UI tự chuyển sang trạng thái đóng cửa mà không cần F5.

---

## 5. Luồng Khách hàng (Customer & Guest Flow)

Thực hiện trên `index.html` và `customer.html` (`assets/js/main.js`, `assets/js/customer.js`):

1. **Tải cấu hình, Danh mục, Menu & Topping**
   - Gọi `GET /api/settings`, `GET /api/categories`, `GET /api/menu` (hỗ trợ lọc `category`, tìm kiếm `q`, `available=true`), `GET /api/toppings` (chỉ lấy topping đang bật `available=true`).
   - Chọn món, size (`M` / `L +5.000đ`), mức đường, mức đá và topping động từ DB.
2. **Đặt hàng & Chống sửa giá (`POST /api/orders`)**
   - Hỗ trợ 2 hình thức:
     - **Tại quán (`dine-in`):** chọn số bàn (`table_code`), tùy chọn nhập mã sinh viên (`student_id`) để giảm 10%; thanh toán *Tiền mặt tại quầy* hoặc *Chuyển khoản VietQR*.
     - **Mang đi (`takeaway`):** nhập tên, địa chỉ giao hàng (`address`), số điện thoại 10 số (`phone_number`); thanh toán *Thanh toán khi nhận hàng* hoặc *Chuyển khoản VietQR*.
   - **Quy tắc bảo mật & tính tiền phía Backend:**
     - Nếu là khách vãng lai (`user = None`) hoặc khách đăng nhập (`user.role == "customer"`): kiểm tra giờ mở cửa và chặn `takeaway` trong 30 phút cuối.
     - **Không tin giá từ Frontend:** Backend truy vấn giá gốc từng món từ bảng `products` (chặn món không tồn tại / đã ngừng bán → `400`).
     - Ép giá mọi option/topping về `max(0, price)` để chặn tấn công gửi giá âm nhằm hạ tổng tiền.
     - Kẹp `discount = min(payload.discount, subtotal)` để tổng tiền không bao giờ âm; nếu `payment_method == "cash"` bắt buộc `cash_received >= total` (thiếu trả `400`).
     - Sinh mã đơn duy nhất dạng `BI-YYMMDD-XXXXXX`, lưu `orders` + `order_items` với `status = "waiting"` và `staff_id = user.id` (nếu đã đăng nhập) hoặc `None` (nếu là khách vãng lai).
3. **Thanh toán VietQR động & Tự động hết hạn**
   - Nếu chọn `transfer`, FE dùng thông tin tài khoản ngân hàng từ `/api/settings` (chỉ Admin được sửa) để sinh ảnh VietQR (`img.vietqr.io`) kèm đúng số tiền `total` và nội dung `BLUEISLAND <order_code>`.
   - Khi modal QR đang mở, FE tự poll `GET /api/orders/track?codes=<order_code>` mỗi **4 giây**. Ngay khi nhân viên xác nhận đơn (trạng thái rời `waiting`), mã QR lập tức chuyển sang trạng thái **đã xác nhận / hết hiệu lực** và không hiển thị lại.
4. **Theo dõi đơn & Lịch sử đơn hàng**
   - **Khách vãng lai (không đăng nhập):** mã đơn vừa đặt được lưu cục bộ trong `localStorage` (`blueisland_guest_orders`). Khi vào lại tab *Đơn của tôi*, FE gửi danh sách mã đơn lên `GET /api/orders/track?codes=BI-...` (tối đa 50 mã); Backend **chỉ trả về `order_code` và `status`** để bảo vệ thông tin cá nhân, không cho tra cứu dữ liệu của khách khác.
   - **Khách đã đăng nhập:** FE gọi `GET /api/customer/orders` (có JWT) để lấy toàn bộ lịch sử đơn (tối đa 100 đơn gần nhất) gắn với `user.id`, đồng bộ trên mọi thiết bị.

---

## 6. Luồng Nhân viên POS & Chốt Ca (Staff Flow)

Thực hiện trên `staff.html` (`assets/js/staff.js`), tất cả API nghiệp vụ POS được bảo vệ bởi `require_staff`:

1. **Tạo đơn tại quầy (`POST /api/orders` kèm JWT nhân viên)**
   - Nhân viên chọn món, topping, hình thức phục vụ, phương thức thanh toán (tiền mặt hoặc hiện mã VietQR).
   - Đơn tạo từ POS được gắn `staff_id = user.id` và **không bị chặn** bởi giới hạn giờ đặt online.
2. **Xem hàng chờ & Xử lý vòng đời đơn hàng (`GET /api/orders`, `PATCH /api/orders/{order_id}/status`)**
   - `GET /api/orders` hỗ trợ lọc theo `status`, `from_date`, `to_date` (tối đa 500 đơn mới nhất), hiển thị cả đơn POS lẫn đơn khách vãng lai / khách đăng nhập.
   - 5 trạng thái hợp lệ: `waiting` → `preparing` → `ready` → `completed` hoặc `cancelled` (trạng thái khác trả `422`).
   - Khi nhân viên cập nhật trạng thái cho đơn khách vãng lai (`staff_id == None`), Backend tự ghi nhận `staff_id = user.id` là nhân viên xử lý.
   - Khi nhân viên bấm xác nhận chuyển đơn `waiting` → `preparing`, mã VietQR bên phía khách hàng tự động hết hạn.
3. **Chốt ca làm việc (`POST /api/staff/shifts/close`)**
   - FE gửi mốc thời gian mở ca `started_at_ts` (epoch milliseconds); Backend đặt `ended_at = now` (bỏ microsecond).
   - Backend gom tất cả đơn **không bị hủy (`status != "cancelled"`)** trong khung `[started_at - 1s, ended_at + 1s]` (bù biên ±1 giây tránh lệch làm tròn `DATETIME(0)` của MySQL) thuộc nhân viên hiện tại **cộng với** các đơn khách tự đặt online (`staff_id IS NULL` hoặc thuộc role `customer`), loại trừ đơn do nhân viên/admin khác tạo.
   - Tự tổng hợp `order_count`, `cash_total`, `transfer_total` và lưu bản ghi mới vào bảng `staff_shifts` (`201 Created`).

---

## 7. Luồng Quản trị viên (Admin Flow)

Thực hiện trên `admin.html` (`assets/js/admin.js`), toàn bộ route `/api/admin/*` yêu cầu `require_admin`:

1. **Quản lý Thực đơn (`products`)**
   - Thêm món (`POST /api/admin/menu`, kiểm tra `category_code` hợp lệ và `price > 0`).
   - Sửa món (`PUT /api/admin/menu/{product_id}`): tên, mô tả, giá, URL ảnh, nhãn (`tag`), danh mục, trạng thái còn bán (`is_available`).
   - Xoá món (`DELETE /api/admin/menu/{product_id}`): **ẩn mềm** (`is_available = False`) để bảo toàn lịch sử `order_items` của các đơn hàng cũ.
2. **Quản lý Topping (`toppings`)**
   - Xem toàn bộ (kể cả topping đang tắt) qua `GET /api/toppings?available=false`.
   - Thêm (`POST /api/admin/toppings`), sửa giá / bật tắt (`PUT /api/admin/toppings/{topping_id}`), xoá cứng (`DELETE /api/admin/toppings/{topping_id}`) — đồng bộ tức thì sang trang Khách hàng và Nhân viên.
3. **Quản lý Đơn hàng (`orders`)**
   - Xem danh sách (`GET /api/orders`), cập nhật trạng thái (`PATCH /api/orders/{order_id}/status`).
   - Hủy đơn (`DELETE /api/admin/orders/{order_id}`): chuyển `status = "cancelled"` (chặn hủy đơn đã `completed` → trả `400`).
4. **Quản lý Nhân sự & Bảo vệ tài khoản Admin (`users`)**
   - Xem danh sách (`GET /api/admin/staff`): trả đầy đủ thông tin kèm mức **lương theo giờ (`salary`)**; riêng tài khoản `admin` luôn trả `salary = null`.
   - Tạo nhân viên (`POST /api/admin/staff`): nhận `username`, `full_name`, `password`, `email`, `employee_code`, `role` (`staff`/`admin`), `salary` (VNĐ/giờ; nếu `role == "admin"` tự ép về `0`).
   - Cập nhật nhân viên (`PATCH /api/admin/staff/{user_id}`): sửa họ tên, email/SĐT, tăng/giảm mức lương giờ, đổi mật khẩu (tối thiểu 4 ký tự).
   - Khoá/mở khoá (`PATCH /api/admin/staff/{user_id}/active?active=...`), đặt lại mật khẩu (`POST /api/admin/staff/{user_id}/reset-password`).
   - Xoá nhân viên (`DELETE /api/admin/staff/{user_id}`): tự gỡ liên kết `orders.staff_id = NULL` (giữ nguyên dữ liệu đơn hàng), xóa các bản ghi `staff_shifts` của nhân viên đó rồi xóa tài khoản.
   - **Cơ chế tự bảo vệ tài khoản Admin:** mọi thao tác xóa tài khoản `admin`, khoá tài khoản `admin`, hoặc gán mức lương giờ cho `admin` đều bị Backend chặn và trả `400 Bad Request`.
5. **Lịch sử Ca làm việc (`staff_shifts`)**
   - `GET /api/admin/shifts`: hỗ trợ lọc theo `from_date`, `to_date`, `staff_id` (tối đa 500 ca mới nhất), phục vụ xem lịch sử theo từng tháng, tổng số giờ làm (`ended_at - started_at`), số đơn, tiền mặt và chuyển khoản của từng nhân viên.
6. **Thống kê & Báo cáo** *(tự động loại trừ đơn `cancelled`)*
   - `GET /api/admin/stats/summary?from_date=&to_date=`: tổng số đơn hợp lệ, số đơn hủy, tổng doanh thu, doanh thu tiền mặt, doanh thu chuyển khoản, số đơn đang xử lý (`waiting`/`preparing`/`ready`).
   - `GET /api/admin/stats/daily?days=7` (`1..90`): chuỗi doanh thu & số đơn theo từng ngày liên tiếp.
   - `GET /api/admin/stats/top-products?limit=10` (`1..50`): xếp hạng sản phẩm bán chạy nhất theo tổng số lượng & doanh thu.
7. **Cài đặt hệ thống & Tài khoản VietQR (`store_settings`)**
   - `PUT /api/admin/settings`: cập nhật tên quán, địa chỉ, SĐT, email, giờ mở cửa Thứ 2–Thứ 7 (`openHours`), giờ Chủ nhật (`sundayHours`), công tắc nhận đơn online (`isAcceptingOrders`), số bàn, phụ thu Size L, ưu đãi sinh viên (`studentDiscountPercent` kẹp `0..50%`), và thông tin ngân hàng VietQR (`bankCode`, `bankName`, `bankAccount`, `bankOwner`).
8. **Kiểm duyệt Đánh giá khách hàng (`reviews`)**
   - Khách đã đăng nhập gửi đánh giá qua `POST /api/reviews` (1–5 sao, lưu vào MySQL).
   - Trang chủ tải các đánh giá đang bật hiển thị qua `GET /api/reviews`.
   - Admin xem tất cả đánh giá qua `GET /api/admin/reviews` (hỗ trợ lọc `?rating=`), bấm ẩn/hiện qua `PATCH /api/admin/reviews/{review_id}/visibility` hoặc xoá qua `DELETE /api/admin/reviews/{review_id}`.

---

## 8. Bảng tổng hợp API Endpoints (`blueisland_be`)

| Nhóm | Method | Endpoint | Quyền truy cập | Tham số / Mô tả chính |
|---|---|---|---|---|
| **System** | `GET` | `/api/health` | Public | Kiểm tra server & kết nối MySQL (`database: "connected"`) |
| **Auth** | `POST` | `/api/auth/register` | Public | Đăng ký tài khoản `customer` mới (`201`, trùng trả `409`) |
| **Auth** | `POST` | `/api/auth/login` | Public | Đăng nhập bằng `username` / `email` / `employee_code` → JWT 7 ngày |
| **Auth** | `GET` | `/api/auth/me` | `current_user` | Lấy thông tin tài khoản hiện tại từ JWT |
| **Menu** | `GET` | `/api/categories` | Public | Danh sách danh mục đồ uống |
| **Menu** | `GET` | `/api/menu` | Public | Danh sách món (`?q=&category=&available=true`) |
| **Menu** | `GET` | `/api/menu/{product_id}` | Public | Chi tiết 1 món (`404` nếu không tồn tại) |
| **Menu** | `POST` | `/api/admin/menu` | `require_admin` | Thêm món mới (`201`) |
| **Menu** | `PUT` | `/api/admin/menu/{product_id}` | `require_admin` | Cập nhật thông tin / giá / ảnh / trạng thái món |
| **Menu** | `DELETE` | `/api/admin/menu/{product_id}` | `require_admin` | Ẩn mềm món (`is_available = False`) |
| **Topping** | `GET` | `/api/toppings` | Public | Danh sách topping (`?available=true` hoặc `false`) |
| **Topping** | `POST` | `/api/admin/toppings` | `require_admin` | Thêm topping mới (`201`) |
| **Topping** | `PUT` | `/api/admin/toppings/{topping_id}` | `require_admin` | Sửa tên, giá, bật/tắt topping |
| **Topping** | `DELETE` | `/api/admin/toppings/{topping_id}` | `require_admin` | Xoá cứng topping |
| **Orders** | `POST` | `/api/orders` | `optional_current_user` | Tạo đơn (Guest/Customer bị check giờ & cutoff 30p takeaway; POS không bị chặn; server tự tính giá từ DB) |
| **Orders** | `GET` | `/api/orders/track` | Public | Tra cứu trạng thái theo `?codes=BI-...,BI-...` (tối đa 50 mã; chỉ trả `order_code` & `status`) |
| **Orders** | `GET` | `/api/customer/orders` | `current_user` | Lịch sử tối đa 100 đơn của khách hàng đang đăng nhập |
| **Orders** | `GET` | `/api/orders` | `require_staff` | Danh sách toàn bộ đơn (`?status=&from_date=&to_date=`, tối đa 500) |
| **Orders** | `PATCH` | `/api/orders/{order_id}/status` | `require_staff` | Đổi trạng thái (`waiting`/`preparing`/`ready`/`completed`/`cancelled`) |
| **Orders** | `DELETE` | `/api/admin/orders/{order_id}` | `require_admin` | Hủy đơn (`status = "cancelled"`; chặn hủy đơn `completed`) |
| **Staff** | `GET` | `/api/admin/staff` | `require_admin` | Danh sách tài khoản kèm lương giờ (`admin` trả `salary: null`) |
| **Staff** | `POST` | `/api/admin/staff` | `require_admin` | Tạo tài khoản nhân viên kèm mức lương/giờ (`201`) |
| **Staff** | `PATCH` | `/api/admin/staff/{user_id}` | `require_admin` | Cập nhật họ tên, email/SĐT, lương giờ, mật khẩu (chặn set lương `admin`) |
| **Staff** | `PATCH` | `/api/admin/staff/{user_id}/active` | `require_admin` | Khoá/mở khoá tài khoản (`?active=true\|false`; chặn khoá `admin`) |
| **Staff** | `POST` | `/api/admin/staff/{user_id}/reset-password` | `require_admin` | Đặt lại mật khẩu nhân viên (tối thiểu 4 ký tự) |
| **Staff** | `DELETE` | `/api/admin/staff/{user_id}` | `require_admin` | Xoá nhân viên + ca liên quan & gỡ `staff_id` đơn cũ (chặn xoá `admin`) |
| **Shifts** | `POST` | `/api/staff/shifts/close` | `require_staff` | Chốt ca làm việc (`started_at_ts`), tự tổng hợp đơn + tiền mặt + CK (`201`) |
| **Shifts** | `GET` | `/api/admin/shifts` | `require_admin` | Lịch sử chốt ca (`?from_date=&to_date=&staff_id=`, tối đa 500) |
| **Stats** | `GET` | `/api/admin/stats/summary` | `require_admin` | Thống kê tổng quan (`?from_date=&to_date=`) |
| **Stats** | `GET` | `/api/admin/stats/daily` | `require_admin` | Doanh thu & số đơn theo ngày (`?days=7`, tối đa 90) |
| **Stats** | `GET` | `/api/admin/stats/top-products` | `require_admin` | Top sản phẩm bán chạy (`?limit=10`, tối đa 50) |
| **Settings** | `GET` | `/api/settings` | Public | Cấu hình quán, ngân hàng VietQR & trạng thái mở/cận đóng/đóng cửa GMT+7 |
| **Settings** | `PUT` | `/api/admin/settings` | `require_admin` | Cập nhật cấu hình quán, giờ mở cửa, công tắc nhận đơn & tài khoản VietQR |
| **Reviews** | `GET` | `/api/reviews` | Public | Danh sách đánh giá đang hiển thị trên trang chủ (`is_visible = True`) |
| **Reviews** | `POST` | `/api/reviews` | `current_user` | Khách đã đăng nhập gửi đánh giá 1–5 sao lưu vào MySQL (`201`) |
| **Reviews** | `GET` | `/api/admin/reviews` | `require_admin` | Danh sách toàn bộ đánh giá (kể cả đang ẩn), hỗ trợ lọc `?rating=` |
| **Reviews** | `PATCH` | `/api/admin/reviews/{review_id}/visibility` | `require_admin` | Ẩn hoặc hiện đánh giá trên trang chủ (`{ "visible": true \| false }`) |
| **Reviews** | `DELETE` | `/api/admin/reviews/{review_id}` | `require_admin` | Xoá vĩnh viễn đánh giá (Admin) |
