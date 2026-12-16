# Nhập BaseSettings và SettingsConfigDict từ thư viện pydantic_settings để quản lý cấu hình ứng dụng từ biến môi trường hoặc file .env
from pydantic_settings import BaseSettings, SettingsConfigDict


# Định nghĩa lớp Settings kế thừa từ BaseSettings để chứa toàn bộ cấu hình của Backend
class Settings(BaseSettings):
    # Tên của ứng dụng API, hiển thị trên trang tài liệu Swagger (/docs)
    app_name: str = "BlueIsland Coffee API"
    # Tiền tố (prefix) chung cho tất cả các đường dẫn API (ví dụ: /api/products)
    api_prefix: str = "/api"
    # Khóa bí mật dùng để ký và xác thực JWT token (cần đổi thành chuỗi phức tạp khi deploy thật)
    secret_key: str = "change-me-before-deployment"
    # Thời gian sống của access token tính bằng phút (10080 phút = 7 ngày)
    access_token_expire_minutes: int = 10080
    # Địa chỉ máy chủ MySQL (127.0.0.1 là localhost trên máy hiện tại)
    mysql_host: str = "127.0.0.1"
    # Cổng kết nối mặc định của MySQL
    mysql_port: int = 3306
    # Tên cơ sở dữ liệu (database) trong MySQL
    mysql_database: str = "blueisland_cafe"
    # Tên tài khoản đăng nhập MySQL
    mysql_user: str = "root"
    # Mật khẩu đăng nhập MySQL (để trống nếu không có mật khẩu)
    mysql_password: str = ""
    # Bật SSL/TLS khi kết nối MySQL cloud (như Aiven MySQL yêu cầu ssl-mode=REQUIRED)
    mysql_ssl: bool = False
    # Danh sách các domain/port Frontend được phép gọi API này (cách nhau bởi dấu phẩy) để tránh lỗi CORS
    cors_origins: str = "http://127.0.0.1:5500,http://localhost:5500,http://localhost:8080,http://127.0.0.1:8080"

    # Cấu hình cho Pydantic: tự động đọc từ file ".env" với mã hóa utf-8, bỏ qua các biến thừa nếu có
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def use_mysql_ssl(self) -> bool:
        import os
        env_url = os.getenv("DATABASE_URL", "")
        if "ssl-mode=" in env_url.lower() or "aivencloud.com" in env_url.lower():
            return True
        if self.mysql_ssl or "aivencloud.com" in self.mysql_host.lower():
            return True
        return False

    # Thuộc tính (property) tự động ghép các thông số MySQL thành chuỗi URL kết nối cho SQLAlchemy
    @property
    def database_url(self) -> str:
        import os
        from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit
        # Nếu có biến môi trường DATABASE_URL (ví dụ Aiven Service URI trên Render) thì ưu tiên dùng luôn
        env_url = os.getenv("DATABASE_URL", "").strip()
        if env_url:
            if env_url.startswith("mysql://"):
                env_url = "mysql+pymysql://" + env_url[len("mysql://"):]
            # Gỡ tham số ssl-mode khỏi query string vì PyMySQL truyền SSL qua connect_args
            parts = urlsplit(env_url)
            q = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() != "ssl-mode"]
            if parts.scheme.startswith("mysql") and not any(k.lower() == "charset" for k, _ in q):
                q.append(("charset", "utf8mb4"))
            return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), parts.fragment))
        # Nếu đang chạy trên Render mà chưa cấu hình MYSQL_HOST thì tự động dùng SQLite để deploy chạy được ngay
        if os.getenv("RENDER") and not os.getenv("MYSQL_HOST"):
            return "sqlite:///./blueisland.db"
        # Trả về chuỗi kết nối theo chuẩn: mysql+pymysql://user:pass@host:port/db_name?charset=utf8mb4 (hỗ trợ tiếng Việt có dấu & emoji)
        return (f"mysql+pymysql://{quote_plus(self.mysql_user)}:{quote_plus(self.mysql_password)}"
                f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}?charset=utf8mb4")

    # Thuộc tính (property) chuyển chuỗi cors_origins thành danh sách (list) các URL sạch
    @property
    def allowed_origins(self):
        # Tách chuỗi theo dấu phẩy, xóa khoảng trắng thừa ở hai đầu và loại bỏ phần tử rỗng
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


# Khởi tạo một đối tượng settings duy nhất (Singleton) để các file khác import và dùng chung
settings = Settings()
