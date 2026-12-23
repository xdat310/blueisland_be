import json
import math
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from uuid import uuid4
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from app.config import settings
from app.database import Base, SessionLocal, engine, get_db
from app.models import CafeOrder, Category, OrderItem, Product, Review, StaffShift, StoreSetting, Topping, User
from app.schemas import LoginInput, OrderInput, ProductInput, StatusInput, TokenOut, UserOut
from app.security import current_user, make_token, optional_current_user, require_admin, require_staff, verify_password, hash_password
from app.seed import seed_database

app = FastAPI(title=settings.app_name, version="1.0.0", description="API quản lý quán café BlueIsland")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db)


def product_out(p: Product):
    return {"id": p.id, "name": p.name, "description": p.description, "price": p.price, "image_url": p.image_url, "tag": p.tag, "category_code": p.category.code, "category_name": p.category.name, "is_available": p.is_available}


def order_out(o: CafeOrder):
    return {"id": o.id, "order_code": o.order_code, "order_type": o.order_type, "table_code": o.table_code, "customer_name": o.customer_name, "student_id": o.student_id, "address": o.address, "phone_number": o.phone_number, "payment_method": o.payment_method, "cash_received": o.cash_received, "subtotal": o.subtotal, "discount": o.discount, "total": o.total, "status": o.status, "staff_id": o.staff_id, "staff_name": o.staff.full_name if o.staff else "", "created_at": o.created_at.isoformat() if o.created_at else None, "items": [{"product_id": i.product_id, "name": i.product_name, "quantity": i.quantity, "unit_price": i.unit_price, "options": json.loads(i.options_json), "line_total": i.line_total} for i in o.items]}


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(func.now())
    return {"status": "ok", "service": settings.app_name, "database": "connected"}


@app.post("/api/auth/login", response_model=TokenOut)
def login(payload: LoginInput, db: Session = Depends(get_db)):
    user = db.query(User).filter((User.username == payload.username) | (User.email == payload.username) | (User.employee_code == payload.username)).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Tên đăng nhập hoặc mật khẩu không đúng")
    token = make_token(user)
    # Keep the canonical OAuth-style fields and provide the aliases expected by
    # the current BlueIsland FE login snippet while it is being connected.
    profile = {
        "code": user.employee_code or user.username.upper(),
        "name": user.full_name,
        "email": user.email,
        "shift": "Toàn thời gian",
    }
    return {
        "access_token": token,
        "token": token,
        "role": user.role,
        "isStaff": user.role == "staff",
        "staffProfile": profile if user.role in ("admin", "staff") else None,
        "user": user,
    }


@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@app.get("/api/categories")
def categories(db: Session = Depends(get_db)):
    return [{"id": c.id, "code": c.code, "name": c.name} for c in db.query(Category).order_by(Category.id).all()]


@app.get("/api/menu")
def menu(q: str = "", category: Optional[str] = None, available: bool = True, db: Session = Depends(get_db)):
    query = db.query(Product).join(Category).options(joinedload(Product.category))
    if available:
        query = query.filter(Product.is_available.is_(True))
    if category and category != "all":
        query = query.filter(Category.code == category)
    if q.strip():
        query = query.filter(Product.name.ilike(f"%{q.strip()}%"))
    return [product_out(p) for p in query.order_by(Product.id).all()]


@app.get("/api/menu/{product_id}")
def get_product(product_id: int, db: Session = Depends(get_db)):
    p = db.query(Product).options(joinedload(Product.category)).get(product_id)
    if not p: raise HTTPException(404, "Không tìm thấy món")
    return product_out(p)


@app.post("/api/admin/menu", status_code=201)
def create_product(payload: ProductInput, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    cat = db.query(Category).filter_by(code=payload.category_code).first()
    if not cat: raise HTTPException(400, "Danh mục không hợp lệ")
    p = Product(**payload.model_dump(exclude={"category_code"}), category=cat)
    db.add(p); db.commit(); db.refresh(p)
    return product_out(p)


@app.put("/api/admin/menu/{product_id}")
def update_product(product_id: int, payload: ProductInput, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    p = db.get(Product, product_id); cat = db.query(Category).filter_by(code=payload.category_code).first()
    if not p: raise HTTPException(404, "Không tìm thấy món")
    if not cat: raise HTTPException(400, "Danh mục không hợp lệ")
    for key, value in payload.model_dump(exclude={"category_code"}).items(): setattr(p, key, value)
    p.category = cat; db.commit(); db.refresh(p)
    return product_out(p)


@app.delete("/api/admin/menu/{product_id}")
def delete_product(product_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    p = db.get(Product, product_id)
    if not p: raise HTTPException(404, "Không tìm thấy món")
    p.is_available = False; db.commit()
    return {"message": "Đã ẩn món khỏi thực đơn"}


@app.post("/api/orders", status_code=201)
def create_order(payload: OrderInput, db: Session = Depends(get_db), user: Optional[User] = Depends(optional_current_user)):
    if payload.order_type not in ("dine-in", "takeaway") or payload.payment_method not in ("cash", "transfer"):
        raise HTTPException(422, "Loại đơn hoặc phương thức thanh toán không hợp lệ")
    if user is None or user.role == "customer":
        st_info = _store_open_status(_get_or_create_settings(db))
        if not st_info["isOpen"]:
            raise HTTPException(400, st_info["reason"])
        if payload.order_type == "takeaway" and not st_info["canOrderTakeaway"]:
            raise HTTPException(400, st_info["takeawayClosedReason"] or "Hiện quán không nhận đơn online")
    ids = {line.product_id for line in payload.items}
    products = {p.id: p for p in db.query(Product).filter(Product.id.in_(ids), Product.is_available.is_(True)).all()}
    if len(products) != len(ids): raise HTTPException(400, "Có món không tồn tại hoặc đã ngừng bán")
    subtotal = sum(products[line.product_id].price * line.quantity for line in payload.items)
    discount = min(payload.discount, subtotal); total = subtotal - discount
    if payload.payment_method == "cash" and payload.cash_received < total:
        raise HTTPException(400, "Tiền khách đưa chưa đủ thanh toán")
    order = CafeOrder(order_code=f"BI-{datetime.now():%y%m%d}-{uuid4().hex[:6].upper()}", order_type=payload.order_type,
        table_code=payload.table_code if payload.order_type == "dine-in" else None,
        customer_name=payload.customer_name or "Khách lẻ",
        student_id=payload.student_id if payload.order_type == "dine-in" else None,
        address=payload.address if payload.order_type == "takeaway" else None,
        phone_number=payload.phone_number if payload.order_type == "takeaway" else None,
        payment_method=payload.payment_method, cash_received=payload.cash_received, subtotal=subtotal,
        discount=discount, total=total, status="waiting", staff_id=user.id if user else None)
    for line in payload.items:
        product = products[line.product_id]
        options_cost = sum(max(0, int(opt.get("price", 0))) for opt in line.options)
        unit = product.price + options_cost
        order.items.append(OrderItem(product_id=product.id, product_name=product.name, quantity=line.quantity,
            unit_price=unit, options_json=json.dumps(line.options, ensure_ascii=False), line_total=unit * line.quantity))
    # Tính thêm topping hợp lệ gửi từ POS vào tổng, nhưng tổng giá từng món vẫn lấy từ database.
    subtotal = sum(i.line_total for i in order.items); order.subtotal = subtotal
    order.discount = min(payload.discount, subtotal); order.total = subtotal - order.discount
    if order.payment_method == "cash" and order.cash_received < order.total: raise HTTPException(400, "Tiền khách đưa chưa đủ thanh toán")
    db.add(order); db.commit(); db.refresh(order)
    return order_out(order)


@app.get("/api/orders")
def list_orders(status: Optional[str] = None, from_date: Optional[date] = None, to_date: Optional[date] = None,
                db: Session = Depends(get_db), _: User = Depends(require_staff)):
    q = db.query(CafeOrder).options(joinedload(CafeOrder.staff), joinedload(CafeOrder.items)).order_by(CafeOrder.created_at.desc())
    if status: q = q.filter(CafeOrder.status == status)
    if from_date: q = q.filter(CafeOrder.created_at >= datetime.combine(from_date, time.min))
    if to_date: q = q.filter(CafeOrder.created_at < datetime.combine(to_date + timedelta(days=1), time.min))
    return [order_out(o) for o in q.limit(500).all()]


@app.get("/api/orders/track")
def track_orders(codes: str = Query(default="", max_length=1000), db: Session = Depends(get_db)):
    """Khách chưa đăng nhập tra trạng thái các đơn của mình theo mã đơn (chỉ trả mã và trạng thái, tối đa 50 mã)."""
    wanted = [c.strip() for c in codes.split(",") if c.strip()][:50]
    if not wanted: return []
    rows = db.query(CafeOrder.order_code, CafeOrder.status).filter(CafeOrder.order_code.in_(wanted)).all()
    return [{"order_code": code, "status": status} for code, status in rows]


@app.patch("/api/orders/{order_id}/status")
def set_order_status(order_id: int, payload: StatusInput, db: Session = Depends(get_db), user: User = Depends(require_staff)):
    allowed = {"waiting", "preparing", "ready", "completed", "cancelled"}
    if payload.status not in allowed: raise HTTPException(422, "Trạng thái không hợp lệ")
    o = db.query(CafeOrder).options(joinedload(CafeOrder.staff), joinedload(CafeOrder.items)).get(order_id)
    if not o: raise HTTPException(404, "Không tìm thấy đơn")
    if o.staff_id is None and user.role in ("staff", "admin"):
        o.staff_id = user.id
    o.status = payload.status; db.commit(); db.refresh(o)
    return order_out(o)


@app.delete("/api/admin/orders/{order_id}")
def cancel_order(order_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    o = db.get(CafeOrder, order_id)
    if not o: raise HTTPException(404, "Không tìm thấy đơn")
    if o.status == "completed": raise HTTPException(400, "Không thể hủy đơn đã hoàn thành")
    o.status = "cancelled"; db.commit()
    return {"message": "Đã hủy đơn"}


@app.get("/api/admin/stats/summary")
def stats_summary(from_date: Optional[date] = None, to_date: Optional[date] = None, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    start = datetime.combine(from_date or date.today(), time.min)
    end = datetime.combine((to_date or date.today()) + timedelta(days=1), time.min)
    rows = db.query(CafeOrder).filter(CafeOrder.created_at >= start, CafeOrder.created_at < end).all()
    valid = [o for o in rows if o.status != "cancelled"]
    return {"from_date": start.date(), "to_date": (end - timedelta(days=1)).date(), "order_count": len(valid),
        "cancelled_count": len(rows)-len(valid), "revenue": sum(o.total for o in valid),
        "cash_revenue": sum(o.total for o in valid if o.payment_method == "cash"),
        "transfer_revenue": sum(o.total for o in valid if o.payment_method == "transfer"),
        "active_orders": sum(o.status in ("waiting", "preparing", "ready") for o in valid)}


@app.get("/api/admin/stats/daily")
def stats_daily(days: int = Query(default=7, ge=1, le=90), db: Session = Depends(get_db), _: User = Depends(require_admin)):
    today = date.today(); start = datetime.combine(today - timedelta(days=days-1), time.min)
    rows = db.query(CafeOrder).filter(CafeOrder.created_at >= start, CafeOrder.status != "cancelled").all()
    buckets = {}
    for i in range(days): buckets[(today - timedelta(days=days-1-i)).isoformat()] = {"date": (today-timedelta(days=days-1-i)).isoformat(), "orders": 0, "revenue": 0}
    for o in rows:
        key = o.created_at.date().isoformat()
        if key in buckets: buckets[key]["orders"] += 1; buckets[key]["revenue"] += o.total
    return list(buckets.values())


@app.get("/api/admin/stats/top-products")
def top_products(limit: int = Query(default=10, ge=1, le=50), db: Session = Depends(get_db), _: User = Depends(require_admin)):
    rows = db.query(OrderItem.product_name, func.sum(OrderItem.quantity).label("quantity"), func.sum(OrderItem.line_total).label("revenue"))\
        .join(CafeOrder).filter(CafeOrder.status != "cancelled").group_by(OrderItem.product_name).order_by(func.sum(OrderItem.quantity).desc()).limit(limit).all()
    return [{"name": r.product_name, "quantity": int(r.quantity), "revenue": int(r.revenue)} for r in rows]


@app.get("/api/admin/staff")
def list_staff(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return [
        {
            "id": u.id,
            "username": u.username,
            "full_name": u.full_name,
            "email": u.email,
            "role": u.role,
            "employee_code": u.employee_code,
            "is_active": u.is_active,
            "salary": None if u.role == "admin" else int(u.salary or 0),
        }
        for u in db.query(User).order_by(User.id).all()
    ]


@app.post("/api/admin/staff", status_code=201)
def create_staff(payload: dict, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    required = ("username", "full_name", "password")
    if any(not payload.get(k) for k in required): raise HTTPException(422, "username, full_name và password là bắt buộc")
    if payload.get("role", "staff") not in ("admin", "staff"): raise HTTPException(422, "role phải là admin hoặc staff")
    if db.query(User).filter_by(username=payload["username"]).first(): raise HTTPException(409, "Tên đăng nhập đã tồn tại")
    role_val = payload.get("role", "staff")
    salary_val = 0 if role_val == "admin" else max(0, int(payload.get("salary") or 0))
    u = User(username=payload["username"], full_name=payload["full_name"], email=payload.get("email"), employee_code=payload.get("employee_code"), role=role_val, salary=salary_val, password_hash=hash_password(payload["password"]))
    db.add(u); db.commit(); db.refresh(u)
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "employee_code": u.employee_code, "salary": None if u.role == "admin" else int(u.salary or 0)}


@app.patch("/api/admin/staff/{user_id}/active")
def set_staff_active(user_id: int, active: bool, db: Session = Depends(get_db), admin_user: User = Depends(require_admin)):
    u = db.get(User, user_id)
    if not u: raise HTTPException(404, "Không tìm thấy tài khoản")
    if not active and (u.id == admin_user.id or u.role == "admin"):
        raise HTTPException(400, "Không thể khoá tài khoản quản trị viên")
    u.is_active = active; db.commit()
    return {"id": u.id, "is_active": u.is_active}

@app.patch("/api/admin/staff/{user_id}")
def update_staff(user_id: int, payload: dict, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Không tìm thấy tài khoản")
    if payload.get("full_name"):
        u.full_name = str(payload["full_name"]).strip()
    if "email" in payload:
        u.email = str(payload["email"]).strip() or None
    if "salary" in payload and payload["salary"] is not None:
        if u.role == "admin":
            raise HTTPException(400, "Không áp dụng mức lương theo giờ cho tài khoản quản trị viên")
        try:
            u.salary = max(0, int(payload["salary"]))
        except (TypeError, ValueError):
            raise HTTPException(422, "Mức lương không hợp lệ")
    if payload.get("password"):
        pw = str(payload["password"]).strip()
        if len(pw) < 4:
            raise HTTPException(422, "Mật khẩu phải có ít nhất 4 ký tự")
        u.password_hash = hash_password(pw)
    db.commit()
    db.refresh(u)
    return {
        "id": u.id,
        "username": u.username,
        "full_name": u.full_name,
        "email": u.email,
        "role": u.role,
        "employee_code": u.employee_code,
        "is_active": u.is_active,
        "salary": None if u.role == "admin" else int(u.salary or 0),
    }


@app.delete("/api/admin/staff/{user_id}")
def delete_staff(user_id: int, db: Session = Depends(get_db), admin_user: User = Depends(require_admin)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Không tìm thấy tài khoản")
    if u.id == admin_user.id or u.role == "admin":
        raise HTTPException(400, "Không thể xoá tài khoản quản trị viên")
    db.query(CafeOrder).filter(CafeOrder.staff_id == u.id).update({CafeOrder.staff_id: None})
    db.query(Review).filter(Review.user_id == u.id).update({Review.user_id: None})
    db.query(StaffShift).filter(StaffShift.staff_id == u.id).delete()
    db.delete(u)
    db.commit()
    return {"ok": True, "message": "Đã xoá tài khoản nhân viên"}


@app.post("/api/admin/staff/{user_id}/reset-password")
def reset_staff_password(user_id: int, payload: dict, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Không tìm thấy tài khoản")
    pw = str(payload.get("password") or "").strip()
    if len(pw) < 4:
        raise HTTPException(422, "Mật khẩu phải có ít nhất 4 ký tự")
    u.password_hash = hash_password(pw)
    db.commit()
    return {
        "ok": True,
        "staff": {
            "id": str(u.id),
            "code": u.employee_code or u.username.upper(),
            "name": u.full_name,
        },
    }

@app.post("/api/auth/register", status_code=201, response_model=TokenOut)
def register_customer(payload: dict, db: Session = Depends(get_db)):
    full_name = str(payload.get("full_name") or payload.get("name") or "").strip()
    email_raw = str(payload.get("email") or "").strip().lower()
    email = email_raw or None
    username = str(payload.get("username") or email_raw or "").strip().lower()
    password = str(payload.get("password") or "").strip()

    if not full_name or not username or not password:
        raise HTTPException(422, "Họ tên, tên đăng nhập và mật khẩu là bắt buộc")
    if len(password) < 6:
        raise HTTPException(422, "Mật khẩu phải có ít nhất 6 ký tự")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(409, "Tên đăng nhập đã tồn tại")
    if email and db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "Email đã được đăng ký")

    u = User(
        username=username,
        full_name=full_name,
        email=email,
        role="customer",
        is_active=True,
        password_hash=hash_password(password),
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    token = make_token(u)
    return {
        "access_token": token,
        "token": token,
        "role": "customer",
        "isStaff": False,
        "staffProfile": None,
        "user": u,
    }


@app.get("/api/customer/orders")
def list_customer_orders(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = (
        db.query(CafeOrder)
        .options(joinedload(CafeOrder.staff), joinedload(CafeOrder.items))
        .filter(CafeOrder.staff_id == user.id)
        .order_by(CafeOrder.created_at.desc())
        .limit(100)
        .all()
    )
    return [order_out(o) for o in rows]

@app.post("/api/staff/shifts/close", status_code=201)
def close_staff_shift(payload: dict, db: Session = Depends(get_db), user: User = Depends(require_staff)):
    ended_at = datetime.now().replace(microsecond=0)
    ts = payload.get("started_at_ts")
    if ts:
        try:
            started_at = datetime.fromtimestamp(float(ts) / 1000.0).replace(microsecond=0)
        except Exception:
            started_at = datetime.combine(date.today(), time.min)
    else:
        started_at = datetime.combine(date.today(), time.min)

    # Đếm đơn trong khung giờ ca: đơn do nhân viên này tạo + đơn khách đặt (khách vãng lai / khách đăng nhập)
    # Cộng biên 1 giây ở hai đầu để tránh MySQL DATETIME(0) làm tròn giây làm rơi đơn vừa tạo.
    other_staff_ids = [
        uid for (uid,) in db.query(User.id).filter(User.role.in_(("staff", "admin")), User.id != user.id).all()
    ]
    q = db.query(CafeOrder).filter(
        CafeOrder.status != "cancelled",
        CafeOrder.created_at >= started_at - timedelta(seconds=1),
        CafeOrder.created_at <= ended_at + timedelta(seconds=1),
    )
    if other_staff_ids:
        q = q.filter((CafeOrder.staff_id.is_(None)) | (~CafeOrder.staff_id.in_(other_staff_ids)))
    rows = q.all()
    order_count = len(rows)
    cash_total = sum(o.total for o in rows if o.payment_method == "cash")
    transfer_total = sum(o.total for o in rows if o.payment_method == "transfer")

    sh = StaffShift(
        staff_id=user.id,
        started_at=started_at,
        ended_at=ended_at,
        order_count=order_count,
        cash_total=cash_total,
        transfer_total=transfer_total,
    )
    db.add(sh)
    db.commit()
    db.refresh(sh)
    return {
        "id": sh.id,
        "staff_code": user.employee_code or user.username.upper(),
        "staff_name": user.full_name,
        "started_at": sh.started_at.isoformat(),
        "ended_at": sh.ended_at.isoformat(),
        "order_count": sh.order_count,
        "cash_total": sh.cash_total,
        "transfer_total": sh.transfer_total,
    }


@app.get("/api/admin/shifts")
def list_closed_shifts(
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    staff_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = db.query(StaffShift).options(joinedload(StaffShift.staff))
    if staff_id:
        q = q.filter(StaffShift.staff_id == staff_id)
    if from_date:
        q = q.filter(StaffShift.started_at >= datetime.combine(from_date, time.min))
    if to_date:
        q = q.filter(StaffShift.started_at < datetime.combine(to_date + timedelta(days=1), time.min))
    rows = q.order_by(StaffShift.ended_at.desc()).limit(500).all()
    return [
        {
            "id": sh.id,
            "staff_id": sh.staff_id,
            "staff_code": (sh.staff.employee_code or sh.staff.username.upper()) if sh.staff else f"NV#{sh.staff_id}",
            "staff_name": sh.staff.full_name if sh.staff else "Nhân viên",
            "started_at": sh.started_at.isoformat() if sh.started_at else None,
            "ended_at": sh.ended_at.isoformat() if sh.ended_at else None,
            "order_count": sh.order_count,
            "cash_total": sh.cash_total,
            "transfer_total": sh.transfer_total,
        }
        for sh in rows
    ]


def _get_or_create_settings(db: Session) -> StoreSetting:
    st = db.get(StoreSetting, 1)
    if not st:
        st = StoreSetting(id=1)
        db.add(st)
        db.commit()
        db.refresh(st)
    return st


def _parse_hour_range(text: str, default_range=("07:00", "21:30")):
    m = re.search(r"(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})", str(text or ""))
    if not m:
        return default_range
    oh, om, ch, cm = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    return (f"{oh:02d}:{om:02d}", f"{ch:02d}:{cm:02d}")


def _to_mins(hm: str) -> int:
    h, m = hm.split(":")
    return int(h) * 60 + int(m)


VN_TZ = timezone(timedelta(hours=7))
NEAR_CLOSE_MINUTES = 30


def _store_open_status(st: StoreSetting):
    wk_open, wk_close = _parse_hour_range(st.open_hours, ("07:00", "21:30"))
    sun_open, sun_close = _parse_hour_range(st.sunday_hours, ("08:00", "21:00"))
    now = datetime.now(VN_TZ)
    is_sun = now.weekday() == 6
    open_str, close_str = (sun_open, sun_close) if is_sun else (wk_open, wk_close)
    next_day_open = wk_open if is_sun else (sun_open if now.weekday() == 5 else wk_open)

    oh, om = map(int, open_str.split(":"))
    ch, cm = map(int, close_str.split(":"))
    open_dt = now.replace(hour=oh, minute=om, second=0, microsecond=0)
    close_dt = now.replace(hour=ch, minute=cm, second=0, microsecond=0)
    server_time_ms = int(now.timestamp() * 1000)
    open_at_ms = int(open_dt.timestamp() * 1000)
    close_at_ms = int(close_dt.timestamp() * 1000)
    today_hours = f"{open_str} – {close_str}"

    if not getattr(st, "is_accepting_orders", True):
        msg = "Quán hiện đang tạm ngừng nhận đơn online. Vui lòng quay lại sau!"
        return {
            "isOpen": False,
            "isPaused": True,
            "isNearClose": False,
            "remainingSeconds": 0,
            "nearCloseMinutes": NEAR_CLOSE_MINUTES,
            "canOrderDineIn": False,
            "canOrderTakeaway": False,
            "openTime": open_str,
            "closeTime": close_str,
            "todayHours": today_hours,
            "isSunday": is_sun,
            "nextOpen": open_str,
            "serverTimeMs": server_time_ms,
            "openAtMs": open_at_ms,
            "closeAtMs": close_at_ms,
            "reason": msg,
            "takeawayClosedReason": msg,
        }

    if open_dt <= now < close_dt:
        remaining_secs = max(1, int(math.ceil((close_dt - now).total_seconds())))
        is_near_close = remaining_secs <= NEAR_CLOSE_MINUTES * 60
        return {
            "isOpen": True,
            "isPaused": False,
            "isNearClose": is_near_close,
            "remainingSeconds": remaining_secs,
            "nearCloseMinutes": NEAR_CLOSE_MINUTES,
            "canOrderDineIn": True,
            "canOrderTakeaway": not is_near_close,
            "openTime": open_str,
            "closeTime": close_str,
            "todayHours": today_hours,
            "isSunday": is_sun,
            "nextOpen": open_str,
            "serverTimeMs": server_time_ms,
            "openAtMs": open_at_ms,
            "closeAtMs": close_at_ms,
            "reason": "",
            "takeawayClosedReason": "Hiện quán không nhận đơn online" if is_near_close else "",
        }

    next_open = open_str if now < open_dt else next_day_open
    closed_msg = "Quán hiện đã đóng cửa. Vui lòng quay lại sau!"
    return {
        "isOpen": False,
        "isPaused": False,
        "isNearClose": False,
        "remainingSeconds": 0,
        "nearCloseMinutes": NEAR_CLOSE_MINUTES,
        "canOrderDineIn": False,
        "canOrderTakeaway": False,
        "openTime": open_str,
        "closeTime": close_str,
        "todayHours": today_hours,
        "isSunday": is_sun,
        "nextOpen": next_open,
        "serverTimeMs": server_time_ms,
        "openAtMs": open_at_ms,
        "closeAtMs": close_at_ms,
        "reason": closed_msg,
        "takeawayClosedReason": closed_msg,
    }


def _settings_out(st: StoreSetting):
    status = _store_open_status(st)
    return {
        "storeName": st.store_name,
        "address": st.address,
        "phone": st.phone,
        "email": st.email,
        "openHours": st.open_hours,
        "sundayHours": st.sunday_hours,
        "isAcceptingOrders": bool(getattr(st, "is_accepting_orders", True)),
        "isStoreOpen": status["isOpen"],
        "isPaused": status["isPaused"],
        "isNearClose": status["isNearClose"],
        "remainingSeconds": status["remainingSeconds"],
        "nearCloseMinutes": status["nearCloseMinutes"],
        "canOrderDineIn": status["canOrderDineIn"],
        "canOrderTakeaway": status["canOrderTakeaway"],
        "todayOpenTime": status["openTime"],
        "todayCloseTime": status["closeTime"],
        "todayHours": status["todayHours"],
        "isSunday": status["isSunday"],
        "nextOpen": status["nextOpen"],
        "serverTimeMs": status["serverTimeMs"],
        "openAtMs": status["openAtMs"],
        "closeAtMs": status["closeAtMs"],
        "closedReason": status["reason"],
        "takeawayClosedReason": status["takeawayClosedReason"],
        "tableCount": st.table_count,
        "sizeLSurcharge": st.size_l_surcharge,
        "studentDiscountEnabled": st.student_discount_enabled,
        "studentDiscountPercent": st.student_discount_percent,
        "bankCode": st.bank_code,
        "bankName": st.bank_name,
        "bankAccount": st.bank_account,
        "bankOwner": st.bank_owner,
    }


@app.get("/api/settings")
def get_public_settings(db: Session = Depends(get_db)):
    return _settings_out(_get_or_create_settings(db))


@app.put("/api/admin/settings")
def update_admin_settings(payload: dict, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    st = _get_or_create_settings(db)
    mapping = {
        "storeName": "store_name",
        "address": "address",
        "phone": "phone",
        "email": "email",
        "openHours": "open_hours",
        "sundayHours": "sunday_hours",
        "isAcceptingOrders": "is_accepting_orders",
        "tableCount": "table_count",
        "sizeLSurcharge": "size_l_surcharge",
        "studentDiscountEnabled": "student_discount_enabled",
        "studentDiscountPercent": "student_discount_percent",
        "bankCode": "bank_code",
        "bankName": "bank_name",
        "bankAccount": "bank_account",
        "bankOwner": "bank_owner",
    }
    for key, attr in mapping.items():
        if key in payload and payload[key] is not None:
            val = payload[key]
            if attr == "bank_account":
                val = "".join(ch for ch in str(val) if ch.isalnum())
                if not val:
                    raise HTTPException(400, "Số tài khoản không hợp lệ")
            elif attr == "bank_code":
                val = str(val).strip().upper()
                if not val:
                    raise HTTPException(400, "Vui lòng chọn ngân hàng")
            elif attr == "bank_owner":
                val = str(val).strip().upper()
            elif attr == "student_discount_percent":
                val = max(0, min(50, int(val)))
            setattr(st, attr, val)
    st.updated_at = datetime.now()
    db.commit()
    db.refresh(st)
    return _settings_out(st)


def _topping_out(t: Topping):
    return {
        "id": str(t.id),
        "dbId": t.id,
        "name": t.name,
        "price": int(t.price or 0),
        "available": bool(t.is_available),
    }


@app.get("/api/toppings")
def list_toppings(available: bool = True, db: Session = Depends(get_db)):
    q = db.query(Topping)
    if available:
        q = q.filter(Topping.is_available.is_(True))
    return [_topping_out(t) for t in q.order_by(Topping.id).all()]


@app.post("/api/admin/toppings", status_code=201)
def create_topping(payload: dict, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "Tên topping là bắt buộc")
    price = max(0, int(payload.get("price") or 0))
    t = Topping(name=name, price=price, is_available=bool(payload.get("available", True)))
    db.add(t)
    db.commit()
    db.refresh(t)
    return _topping_out(t)


@app.put("/api/admin/toppings/{topping_id}")
def update_topping(topping_id: int, payload: dict, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    t = db.get(Topping, topping_id)
    if not t:
        raise HTTPException(404, "Không tìm thấy topping")
    if "name" in payload and str(payload["name"]).strip():
        t.name = str(payload["name"]).strip()
    if "price" in payload and payload["price"] is not None:
        t.price = max(0, int(payload["price"]))
    if "available" in payload and payload["available"] is not None:
        t.is_available = bool(payload["available"])
    db.commit()
    db.refresh(t)
    return _topping_out(t)


@app.delete("/api/admin/toppings/{topping_id}")
def delete_topping(topping_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    t = db.get(Topping, topping_id)
    if not t:
        raise HTTPException(404, "Không tìm thấy topping")
    db.delete(t)
    db.commit()
    return {"ok": True}


def _review_out(r: Review):
    return {
        "id": str(r.id),
        "dbId": r.id,
        "userId": r.user_id,
        "name": r.user_name,
        "userName": r.user_name,
        "role": r.user_role or "Thành viên BlueIsland",
        "userRole": r.user_role or "Thành viên BlueIsland",
        "rating": int(r.rating or 5),
        "content": r.content,
        "comment": r.content,
        "visible": bool(r.is_visible),
        "createdAt": r.created_at.isoformat() if r.created_at else None,
    }


@app.get("/api/reviews")
def list_public_reviews(db: Session = Depends(get_db)):
    rows = (
        db.query(Review)
        .filter(Review.is_visible.is_(True))
        .order_by(Review.created_at.desc(), Review.id.desc())
        .limit(100)
        .all()
    )
    return [_review_out(r) for r in rows]


@app.post("/api/reviews", status_code=201)
def create_review(payload: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    content = str(payload.get("content") or payload.get("comment") or "").strip()
    if not content:
        raise HTTPException(422, "Vui lòng nhập nội dung đánh giá")
    if len(content) > 1000:
        raise HTTPException(422, "Nội dung đánh giá tối đa 1000 ký tự")
    try:
        rating = int(payload.get("rating", 5))
    except (TypeError, ValueError):
        raise HTTPException(422, "Số sao đánh giá không hợp lệ")
    if rating < 1 or rating > 5:
        raise HTTPException(422, "Số sao đánh giá phải từ 1 đến 5")

    if user.role == "admin":
        role_label = "Quản trị viên"
    elif user.role == "staff":
        role_label = f"Nhân viên ({user.employee_code or user.username.upper()})"
    else:
        role_label = str(payload.get("userRole") or "Thành viên BlueIsland").strip()[:80] or "Thành viên BlueIsland"

    r = Review(
        user_id=user.id,
        user_name=user.full_name or user.username,
        user_role=role_label,
        rating=rating,
        content=content,
        is_visible=True,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return _review_out(r)


@app.get("/api/admin/reviews")
def list_admin_reviews(rating: Optional[int] = Query(default=None, ge=1, le=5), db: Session = Depends(get_db), _: User = Depends(require_admin)):
    q = db.query(Review)
    if rating is not None:
        q = q.filter(Review.rating == rating)
    rows = q.order_by(Review.created_at.desc(), Review.id.desc()).limit(200).all()
    return [_review_out(r) for r in rows]


@app.patch("/api/admin/reviews/{review_id}/visibility")
def set_review_visibility(review_id: int, payload: dict, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    r = db.get(Review, review_id)
    if not r:
        raise HTTPException(404, "Không tìm thấy đánh giá")
    if "visible" not in payload:
        raise HTTPException(422, "Thiếu trạng thái hiển thị (visible)")
    r.is_visible = bool(payload["visible"])
    db.commit()
    db.refresh(r)
    return _review_out(r)


@app.delete("/api/admin/reviews/{review_id}")
def delete_review(review_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    r = db.get(Review, review_id)
    if not r:
        raise HTTPException(404, "Không tìm thấy đánh giá")
    db.delete(r)
    db.commit()
    return {"ok": True}


# Phục vụ trực tiếp Frontend trên cùng cổng (đặt cuối file để ưu tiên /api/*)
from pathlib import Path as _Path
from fastapi.staticfiles import StaticFiles

_fe_candidates = [
    _Path(__file__).parent.parent.parent / "BlueIsland fe",
    _Path(__file__).parent.parent.parent / "blueisland-fe" / "blueisland-fe",
    _Path(__file__).parent.parent.parent / "blueisland_fe",
]
for _fe_dir in _fe_candidates:
    if _fe_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(_fe_dir), html=True), name="frontend")
        break

