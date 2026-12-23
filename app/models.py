from datetime import datetime
from typing import Optional, List
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, Enum, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[Optional[str]] = mapped_column(String(160), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(Enum("admin", "staff", "customer", name="user_role"), default="staff")
    employee_code: Mapped[Optional[str]] = mapped_column(String(30), unique=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    salary: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    products: Mapped[List["Product"]] = relationship(back_populates="category")


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    price: Mapped[int] = mapped_column(Integer)
    image_url: Mapped[str] = mapped_column(String(500), default="")
    tag: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    category: Mapped[Category] = relationship(back_populates="products")


class CafeOrder(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    order_type: Mapped[str] = mapped_column(Enum("dine-in", "takeaway", name="order_type"))
    table_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    customer_name: Mapped[str] = mapped_column(String(120), default="Khách lẻ")
    student_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    phone_number: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    payment_method: Mapped[str] = mapped_column(Enum("cash", "transfer", name="payment_method"))
    cash_received: Mapped[int] = mapped_column(Integer, default=0)
    subtotal: Mapped[int] = mapped_column(Integer)
    discount: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Enum("waiting", "preparing", "ready", "completed", "cancelled", name="order_status"), default="waiting", index=True)
    staff_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), index=True)
    items: Mapped[List["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    staff: Mapped[User] = relationship()


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    product_name: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)
    options_json: Mapped[str] = mapped_column(Text, default="[]")
    line_total: Mapped[int] = mapped_column(Integer)
    order: Mapped[CafeOrder] = relationship(back_populates="items")
    product: Mapped[Product] = relationship()


class StaffShift(Base):
    __tablename__ = "staff_shifts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    order_count: Mapped[int] = mapped_column(Integer, default=0)
    cash_total: Mapped[int] = mapped_column(Integer, default=0)
    transfer_total: Mapped[int] = mapped_column(Integer, default=0)
    staff: Mapped["User"] = relationship()


class StoreSetting(Base):
    __tablename__ = "store_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_name: Mapped[str] = mapped_column(String(120), default="BlueIsland Coffee")
    address: Mapped[str] = mapped_column(String(255), default="Khuôn viên Trường ĐH Thăng Long, Đường Nghiêm Xuân Yêm, Đại Kim, Hoàng Mai, Hà Nội")
    phone: Mapped[str] = mapped_column(String(30), default="0901 234 567")
    email: Mapped[str] = mapped_column(String(120), default="tlu@blueisland.vn")
    open_hours: Mapped[str] = mapped_column(String(120), default="07:00 - 21:30")
    sunday_hours: Mapped[str] = mapped_column(String(120), default="08:00 - 21:00")
    is_accepting_orders: Mapped[bool] = mapped_column(Boolean, default=True)
    table_count: Mapped[int] = mapped_column(Integer, default=15)
    size_l_surcharge: Mapped[int] = mapped_column(Integer, default=5000)
    student_discount_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    student_discount_percent: Mapped[int] = mapped_column(Integer, default=10)
    bank_code: Mapped[str] = mapped_column(String(30), default="MB")
    bank_name: Mapped[str] = mapped_column(String(120), default="MB Bank (Quân Đội)")
    bank_account: Mapped[str] = mapped_column(String(50), default="999988886666")
    bank_owner: Mapped[str] = mapped_column(String(120), default="BLUEISLAND COFFEE")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, server_default=func.now())


class Topping(Base):
    __tablename__ = "toppings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    price: Mapped[int] = mapped_column(Integer, default=0)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    user_name: Mapped[str] = mapped_column(String(120))
    user_role: Mapped[str] = mapped_column(String(80), default="Thành viên BlueIsland")
    rating: Mapped[int] = mapped_column(Integer, default=5)
    content: Mapped[str] = mapped_column(Text)
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), index=True)


