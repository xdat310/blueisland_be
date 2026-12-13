# Tài liệu các luồng hoạt động (System Flows) — Blue Island Coffee

Tài liệu này mô tả đầy đủ các luồng nghiệp vụ và luồng dữ liệu giữa Frontend (`xdat310/blueisland-fe`) và Backend (`xdat310/blueisland_be`).

---

## 1. Kiến trúc tổng quan

- **Frontend (`xdat310/blueisland-fe`):** HTML/CSS/JS tĩnh gồm 4 trang chính:
  - `index.html`: Trang chủ giới thiệu quán, không gian, menu nổi bật.
  - `customer.html`: Trang đặt món, theo dõi đơn hàng và lịch sử đơn của khách hàng.
  - `staff.html`: Trang xử lý đơn hàng và chốt ca dành cho nhân viên.
  - `admin.html`: Trang quản trị toàn bộ hệ thống (Menu, Topping, Đơn hàng, Nhân sự, Thống kê, Ca làm việc, Cài đặt).
- **Backend (`xdat310/blueisland_be`):** FastAPI (Python) cung cấp REST API `/api/*`, xác thực JWT, phân quyền theo vai trò (`customer`, `staff`, `admin`).

---

## 2. Luồng Xác thực & Phân quyền (Auth & RBAC)

1. **Đăng ký tài khoản khách hàng (`POST /api/auth/register`)**
   - Khách hàng nhập thông tin đăng ký trên `customer.html`.
   - Backend kiểm tra trùng lặp, mã hoá mật khẩu và tạo tài khoản với vai trò `customer`.
2. **Đăng nhập (`POST /api/auth/login`)**
   - Người dùng (`customer`, `staff`, `admin`) gửi thông tin đăng nhập.
   - Backend xác thực và trả về Access Token (JWT).
   - Frontend lưu token (qua `assets/js/api.js`) để đính kèm vào header `Authorization: Bearer <token>` cho các request tiếp theo.
3. **Kiểm tra phiên đăng nhập (`GET /api/auth/me`)**
   - Khi tải trang `customer.html`, `staff.html` hoặc `admin.html`, Frontend gọi `/api/auth/me` để lấy thông tin user hiện tại và kiểm tra đúng quyền truy cập.

---

## 3. Luồng Khách hàng (Customer Flow)

Thực hiện trên `index.html` và `customer.html` (`assets/js/customer.js`, `assets/js/main.js`):

1. **Xem Menu, Danh mục & Topping**
   - Frontend gọi `GET /api/categories`, `GET /api/menu`, `GET /api/toppings` (và `GET /api/menu/{product_id}` khi xem chi tiết món).
   - Khách hàng chọn món, size/ghi chú và topping đi kèm, thêm vào giỏ hàng.
2. **Đặt hàng (`POST /api/orders`)**
   - Khách hàng xác nhận giỏ hàng và thông tin đặt món.
   - Backend tạo đơn hàng mới, tính tổng tiền (bao gồm giá món + topping) và trả về mã đơn hàng.
3. **Theo dõi đơn hàng (`GET /api/orders/track`)**
   - Khách hàng nhập mã đơn hàng (hoặc số điện thoại) để tra cứu trạng thái xử lý theo thời gian thực.
4. **Xem lịch sử đơn hàng (`GET /api/customer/orders`)**
   - Khách hàng đã đăng nhập xem lại toàn bộ các đơn hàng đã đặt trước đó.

---

## 4. Luồng Nhân viên (Staff Flow)

Thực hiện trên `staff.html` (`assets/js/staff.js`):

1. **Xem danh sách đơn hàng (`GET /api/orders`)**
   - Nhân viên đăng nhập vào `staff.html`, hệ thống tải danh sách đơn hàng hiện tại.
2. **Cập nhật trạng thái đơn hàng (`PATCH /api/orders/{order_id}/status`)**
   - Nhân viên chuyển trạng thái đơn qua các bước (ví dụ: chờ xác nhận → đang pha chế → hoàn thành / đã giao / huỷ).
3. **Chốt ca làm việc (`POST /api/staff/shifts/close`)**
   - Cuối ca, nhân viên thực hiện chốt ca để ghi nhận doanh thu và số đơn đã xử lý trong ca lên hệ thống.

---

## 5. Luồng Quản trị viên (Admin Flow)

Thực hiện trên `admin.html` (`assets/js/admin.js`):

1. **Quản lý Menu & Topping**
   - Menu: Thêm (`POST /api/admin/menu`), Sửa (`PUT /api/admin/menu/{product_id}`), Xoá (`DELETE /api/admin/menu/{product_id}`).
   - Topping: Xem (`GET /api/toppings`), Thêm (`POST /api/admin/toppings`), Sửa (`PUT /api/admin/toppings/{topping_id}`), Xoá (`DELETE /api/admin/toppings/{topping_id}`).
2. **Quản lý Đơn hàng**
   - Xem toàn bộ đơn (`GET /api/orders`), cập nhật trạng thái (`PATCH /api/orders/{order_id}/status`), hoặc xoá đơn (`DELETE /api/admin/orders/{order_id}`).
3. **Quản lý Nhân sự (Staff)**
   - Xem danh sách (`GET /api/admin/staff`), tạo tài khoản nhân viên (`POST /api/admin/staff`), cập nhật thông tin (`PATCH /api/admin/staff/{user_id}`), khoá/mở khoá (`PATCH /api/admin/staff/{user_id}/active`), reset mật khẩu (`POST /api/admin/staff/{user_id}/reset-password`), xoá (`DELETE /api/admin/staff/{user_id}`).
4. **Thống kê & Báo cáo**
   - Tổng quan doanh thu/đơn hàng (`GET /api/admin/stats/summary`).
   - Doanh thu theo ngày (`GET /api/admin/stats/daily`).
   - Top sản phẩm bán chạy (`GET /api/admin/stats/top-products`).
5. **Quản lý Ca làm việc & Cài đặt**
   - Xem lịch sử chốt ca (`GET /api/admin/shifts`).
   - Xem và cập nhật cài đặt hệ thống (`GET /api/settings`, `PUT /api/admin/settings`).

---

## 6. Bảng tổng hợp API Endpoints (`blueisland_be`)

| Nhóm | Method | Endpoint | Mô tả |
|---|---|---|---|
| System | `GET` | `/api/health` | Kiểm tra trạng thái server |
| Auth | `POST` | `/api/auth/register` | Đăng ký tài khoản khách hàng |
| Auth | `POST` | `/api/auth/login` | Đăng nhập lấy JWT |
| Auth | `GET` | `/api/auth/me` | Lấy thông tin user đang đăng nhập |
| Menu | `GET` | `/api/categories` | Lấy danh sách danh mục |
| Menu | `GET` | `/api/menu` | Lấy danh sách món |
| Menu | `GET` | `/api/menu/{product_id}` | Lấy chi tiết món |
| Menu | `POST` | `/api/admin/menu` | Thêm món mới (Admin) |
| Menu | `PUT` | `/api/admin/menu/{product_id}` | Cập nhật món (Admin) |
| Menu | `DELETE` | `/api/admin/menu/{product_id}` | Xoá món (Admin) |
| Topping | `GET` | `/api/toppings` | Lấy danh sách topping |
| Topping | `POST` | `/api/admin/toppings` | Thêm topping (Admin) |
| Topping | `PUT` | `/api/admin/toppings/{topping_id}` | Cập nhật topping (Admin) |
| Topping | `DELETE` | `/api/admin/toppings/{topping_id}` | Xoá topping (Admin) |
| Orders | `POST` | `/api/orders` | Tạo đơn hàng mới |
| Orders | `GET` | `/api/orders` | Lấy danh sách đơn hàng |
| Orders | `GET` | `/api/orders/track` | Tra cứu đơn hàng |
| Orders | `GET` | `/api/customer/orders` | Lịch sử đơn của khách hàng |
| Orders | `PATCH` | `/api/orders/{order_id}/status` | Cập nhật trạng thái đơn |
| Orders | `DELETE` | `/api/admin/orders/{order_id}` | Xoá đơn hàng (Admin) |
| Staff | `GET` | `/api/admin/staff` | Danh sách nhân viên (Admin) |
| Staff | `POST` | `/api/admin/staff` | Tạo nhân viên (Admin) |
| Staff | `PATCH` | `/api/admin/staff/{user_id}` | Sửa thông tin nhân viên (Admin) |
| Staff | `PATCH` | `/api/admin/staff/{user_id}/active` | Bật/tắt trạng thái nhân viên (Admin) |
| Staff | `POST` | `/api/admin/staff/{user_id}/reset-password` | Reset mật khẩu nhân viên (Admin) |
| Staff | `DELETE` | `/api/admin/staff/{user_id}` | Xoá nhân viên (Admin) |
| Shifts | `POST` | `/api/staff/shifts/close` | Nhân viên chốt ca |
| Shifts | `GET` | `/api/admin/shifts` | Xem lịch sử chốt ca (Admin) |
| Stats | `GET` | `/api/admin/stats/summary` | Thống kê tổng quan (Admin) |
| Stats | `GET` | `/api/admin/stats/daily` | Thống kê theo ngày (Admin) |
| Stats | `GET` | `/api/admin/stats/top-products` | Top sản phẩm bán chạy (Admin) |
| Settings | `GET` | `/api/settings` | Lấy cài đặt hệ thống |
| Settings | `PUT` | `/api/admin/settings` | Cập nhật cài đặt hệ thống (Admin) |
