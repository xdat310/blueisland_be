import ssl
# Nhập create_engine để tạo kết nối tới cơ sở dữ liệu
from sqlalchemy import create_engine
# Nhập DeclarativeBase (lớp cha cho các bảng Model) và sessionmaker (tạo phiên làm việc với DB)
from sqlalchemy.orm import DeclarativeBase, sessionmaker
# Nhập đối tượng settings từ file config.py để lấy chuỗi database_url
from app.config import settings

# Tạo Engine kết nối tới DB (nếu là SQLite thì thêm check_same_thread=False để FastAPI dùng đa luồng an toàn):
# - pool_pre_ping=True: kiểm tra kết nối còn sống trước khi dùng (tránh lỗi mất kết nối bất ngờ)
# - pool_recycle=1800: tự động làm mới kết nối sau 1800 giây (30 phút) để tránh bị MySQL ngắt do timeout
if settings.database_url.startswith("sqlite"):
    engine = create_engine(settings.database_url, connect_args={"check_same_thread": False})
else:
    connect_args = {}
    if settings.use_mysql_ssl:
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ssl_ctx
    engine = create_engine(settings.database_url, pool_pre_ping=True, pool_recycle=1800, connect_args=connect_args)
# Tạo nhà máy sinh ra Session (phiên giao dịch DB):
# - bind=engine: gắn với engine vừa tạo
# - autoflush=False: không tự động đẩy thay đổi xuống DB trước khi commit
# - autocommit=False: không tự động lưu thay đổi, phải gọi db.commit() thủ công để đảm bảo an toàn dữ liệu
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


# Định nghĩa lớp Base kế thừa từ DeclarativeBase; tất cả các bảng (Model) trong models.py sẽ kế thừa lớp này
class Base(DeclarativeBase):
    pass


# Hàm Dependency (cung cấp phiên làm việc DB) cho mỗi request API của FastAPI
def get_db():
    # Mở một phiên kết nối DB mới
    db = SessionLocal()
    try:
        # Trả về phiên DB cho hàm xử lý API sử dụng (tạm dừng ở đây cho đến khi API xử lý xong)
        yield db
    finally:
        # Dù API chạy thành công hay bị lỗi, khối finally luôn chạy để đóng kết nối DB, tránh rò rỉ bộ nhớ
        db.close()
