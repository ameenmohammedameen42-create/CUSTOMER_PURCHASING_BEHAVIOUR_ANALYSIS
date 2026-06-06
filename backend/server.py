"""
Buylytics - Customer Analytics Dashboard
Flask backend wrapped with ASGI adapter so supervisor's uvicorn can host it.
"""
import os
import io
import json
import logging
from pathlib import Path
from datetime import datetime, timezone, timedelta

import bcrypt
from dotenv import load_dotenv
from flask import Flask, request, jsonify, send_file, g
from flask_cors import CORS
from flask_jwt_extended import (
    JWTManager, create_access_token, jwt_required,
    get_jwt_identity, get_jwt
)
from sqlalchemy import (
    create_engine, Column, Integer, String, Float, DateTime, ForeignKey, Text, Boolean, func
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship, scoped_session
from asgiref.wsgi import WsgiToAsgi

# ----- Setup -----
ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("buylytics")

DB_PATH = ROOT_DIR / "customer_analytics.db"
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
_SessionFactory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
SessionLocal = scoped_session(_SessionFactory)
Base = declarative_base()

# ----- Models -----
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(160), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), default="user")  # admin | user
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(160), unique=True, nullable=False, index=True)
    phone = Column(String(40))
    age = Column(Integer)
    gender = Column(String(20))
    city = Column(String(80))
    country = Column(String(80))
    segment = Column(String(40))  # populated by ML
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    orders = relationship("Order", back_populates="customer", cascade="all,delete")

class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    category = Column(String(80))
    price = Column(Float, nullable=False)
    stock = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, default=1)
    amount = Column(Float, nullable=False)
    order_date = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    status = Column(String(30), default="completed")
    customer = relationship("Customer", back_populates="orders")
    product = relationship("Product")

class ActivityLog(Base):
    __tablename__ = "activity_logs"
    id = Column(Integer, primary_key=True)
    user_email = Column(String(160))
    action = Column(String(120))
    detail = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

class PasswordReset(Base):
    __tablename__ = "password_resets"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token = Column(String(80), unique=True, index=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(engine)

# Expose as `Session` for the seed_data debug check in problem statement
Session = SessionLocal

# ----- Flask app -----
flask_app = Flask(__name__)
flask_app.config["JWT_SECRET_KEY"] = os.environ.get("JWT_SECRET", "buylytics-dev-secret-change-me")
flask_app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(days=7)
jwt = JWTManager(flask_app)
CORS(flask_app, resources={r"/api/*": {"origins": "*"}}, supports_credentials=True)

def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

def verify_password(pw: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), h.encode())
    except Exception:
        return False

def log_activity(email, action, detail=""):
    # Use an independent session so we don't disturb the request-scoped one
    s = _SessionFactory()
    try:
        s.add(ActivityLog(user_email=email, action=action, detail=detail))
        s.commit()
    finally:
        s.close()

@flask_app.teardown_request
def remove_session(_exc):
    SessionLocal.remove()

def admin_required(fn):
    from functools import wraps
    @wraps(fn)
    @jwt_required()
    def wrapper(*a, **kw):
        claims = get_jwt()
        if claims.get("role") != "admin":
            return jsonify({"msg": "admin only"}), 403
        return fn(*a, **kw)
    return wrapper

# ----- Health -----
@flask_app.get("/api/health")
def health():
    return {"status": "healthy", "message": "Customer Analytics API is running"}

# ----- Auth -----
@flask_app.post("/api/register")
def register():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    pw = data.get("password") or ""
    if not (name and email and pw):
        return {"msg": "name, email, password required"}, 400
    s = SessionLocal()
    if s.query(User).filter_by(email=email).first():
        return {"msg": "email already registered"}, 409
    u = User(name=name, email=email, password_hash=hash_password(pw),
             role=data.get("role", "user"))
    s.add(u); s.commit()
    token = create_access_token(identity=email, additional_claims={"role": u.role, "name": u.name})
    log_activity(email, "register", f"new user {email}")
    return {"access_token": token, "user": {"id": u.id, "name": u.name, "email": u.email, "role": u.role}}

@flask_app.post("/api/login")
def login():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    pw = data.get("password") or ""
    s = SessionLocal()
    u = s.query(User).filter_by(email=email).first()
    if not u or not verify_password(pw, u.password_hash):
        return {"msg": "invalid credentials"}, 401
    token = create_access_token(identity=email, additional_claims={"role": u.role, "name": u.name})
    log_activity(email, "login", "")
    return {"access_token": token, "user": {"id": u.id, "name": u.name, "email": u.email, "role": u.role}}

@flask_app.post("/api/logout")
@jwt_required()
def logout():
    log_activity(get_jwt_identity(), "logout", "")
    return {"msg": "logged out"}

@flask_app.get("/api/me")
@jwt_required()
def me():
    email = get_jwt_identity()
    s = SessionLocal()
    u = s.query(User).filter_by(email=email).first()
    if not u:
        return {"msg": "not found"}, 404
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role}

@flask_app.post("/api/password-reset/request")
def password_reset_request():
    import secrets
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    if not email:
        return {"msg": "email required"}, 400
    s = SessionLocal()
    u = s.query(User).filter_by(email=email).first()
    if not u:
        # Don't leak which emails exist
        return {"msg": "If the email is registered, a reset token has been issued.", "token": None}
    token = secrets.token_urlsafe(24)
    pr = PasswordReset(
        user_id=u.id, token=token,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    s.add(pr); s.commit()
    log_activity(email, "password_reset_request", "")
    # Demo mode: return the token directly so the user can complete the flow without email infra.
    return {"msg": "Reset token issued (demo mode — token returned in response).",
            "token": token, "expires_in_minutes": 30}

@flask_app.post("/api/password-reset/confirm")
def password_reset_confirm():
    data = request.get_json() or {}
    token = (data.get("token") or "").strip()
    new_password = data.get("new_password") or ""
    if not token or len(new_password) < 4:
        return {"msg": "token and new_password (>=4 chars) required"}, 400
    s = SessionLocal()
    pr = s.query(PasswordReset).filter_by(token=token, used=False).first()
    if not pr:
        return {"msg": "invalid or used token"}, 400
    expires = pr.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        return {"msg": "token expired"}, 400
    u = s.query(User).get(pr.user_id)
    if not u:
        return {"msg": "user not found"}, 404
    u.password_hash = hash_password(new_password)
    pr.used = True
    s.commit()
    log_activity(u.email, "password_reset_confirm", "")
    return {"msg": "Password updated. You can now sign in."}

# ----- Analytics Dashboard -----
@flask_app.get("/api/analytics/dashboard")
@jwt_required()
def dashboard():
    s = SessionLocal()
    total_customers = s.query(Customer).count()
    total_orders = s.query(Order).count()
    total_sales = s.query(func.coalesce(func.sum(Order.amount), 0.0)).scalar() or 0.0
    avg_purchase = (total_sales / total_orders) if total_orders else 0.0

    # Monthly trend (last 12 months)
    rows = s.query(
        func.strftime("%Y-%m", Order.order_date).label("ym"),
        func.sum(Order.amount), func.count(Order.id)
    ).group_by("ym").order_by("ym").all()
    monthly = [{"month": r[0], "sales": float(r[1] or 0), "orders": int(r[2] or 0)} for r in rows][-12:]

    # Age distribution
    buckets = {"18-25": 0, "26-35": 0, "36-45": 0, "46-55": 0, "56+": 0}
    for (age,) in s.query(Customer.age).all():
        if age is None: continue
        if age <= 25: buckets["18-25"] += 1
        elif age <= 35: buckets["26-35"] += 1
        elif age <= 45: buckets["36-45"] += 1
        elif age <= 55: buckets["46-55"] += 1
        else: buckets["56+"] += 1
    age_dist = [{"range": k, "count": v} for k, v in buckets.items()]

    # Category sales
    cat_rows = s.query(Product.category, func.sum(Order.amount)).join(Order, Order.product_id == Product.id)\
        .group_by(Product.category).all()
    categories = [{"category": c or "Other", "sales": float(v or 0)} for c, v in cat_rows]

    # Recent customers
    recents = s.query(Customer).order_by(Customer.created_at.desc()).limit(8).all()
    recent_list = [{"id": c.id, "name": c.name, "email": c.email, "city": c.city,
                    "segment": c.segment, "created_at": c.created_at.isoformat() if c.created_at else None}
                   for c in recents]

    # Top products
    top_rows = s.query(Product.name, func.sum(Order.amount), func.count(Order.id))\
        .join(Order, Order.product_id == Product.id)\
        .group_by(Product.id).order_by(func.sum(Order.amount).desc()).limit(5).all()
    top_products = [{"name": n, "sales": float(s_ or 0), "orders": int(o or 0)} for n, s_, o in top_rows]

    return {
        "kpis": {
            "total_customers": total_customers,
            "total_orders": total_orders,
            "total_sales": round(float(total_sales), 2),
            "avg_purchase": round(float(avg_purchase), 2),
        },
        "monthly_sales": monthly,
        "age_distribution": age_dist,
        "category_sales": categories,
        "recent_customers": recent_list,
        "top_products": top_products,
    }

# ----- Customers -----
def customer_to_dict(c, total_spent=None, order_count=None):
    return {
        "id": c.id, "name": c.name, "email": c.email, "phone": c.phone,
        "age": c.age, "gender": c.gender, "city": c.city, "country": c.country,
        "segment": c.segment,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "total_spent": total_spent, "order_count": order_count,
    }

@flask_app.get("/api/customers")
@jwt_required()
def list_customers():
    s = SessionLocal()
    q = request.args.get("q", "").strip().lower()
    segment = request.args.get("segment", "").strip()
    query = s.query(Customer)
    if q:
        query = query.filter((func.lower(Customer.name).like(f"%{q}%")) | (func.lower(Customer.email).like(f"%{q}%")) | (func.lower(Customer.city).like(f"%{q}%")))
    if segment:
        query = query.filter(Customer.segment == segment)
    customers = query.order_by(Customer.created_at.desc()).limit(500).all()
    # totals
    totals = dict(s.query(Order.customer_id, func.sum(Order.amount)).group_by(Order.customer_id).all())
    counts = dict(s.query(Order.customer_id, func.count(Order.id)).group_by(Order.customer_id).all())
    return jsonify([
        customer_to_dict(c, float(totals.get(c.id, 0.0)), int(counts.get(c.id, 0)))
        for c in customers
    ])

@flask_app.post("/api/customers")
@jwt_required()
def add_customer():
    s = SessionLocal()
    d = request.get_json() or {}
    if not d.get("name") or not d.get("email"):
        return {"msg": "name and email required"}, 400
    if s.query(Customer).filter_by(email=d["email"].lower()).first():
        return {"msg": "email already exists"}, 409
    c = Customer(
        name=d["name"], email=d["email"].lower(), phone=d.get("phone"),
        age=d.get("age"), gender=d.get("gender"),
        city=d.get("city"), country=d.get("country"), segment=d.get("segment", "New"),
    )
    s.add(c); s.commit()
    log_activity(get_jwt_identity(), "create_customer", c.email)
    return customer_to_dict(c, 0.0, 0), 201

@flask_app.put("/api/customers/<int:cid>")
@jwt_required()
def edit_customer(cid):
    s = SessionLocal()
    c = s.query(Customer).get(cid)
    if not c: return {"msg": "not found"}, 404
    d = request.get_json() or {}
    for k in ["name", "email", "phone", "age", "gender", "city", "country", "segment"]:
        if k in d: setattr(c, k, d[k])
    s.commit()
    log_activity(get_jwt_identity(), "update_customer", c.email)
    return customer_to_dict(c)

@flask_app.delete("/api/customers/<int:cid>")
@jwt_required()
def delete_customer(cid):
    s = SessionLocal()
    c = s.query(Customer).get(cid)
    if not c: return {"msg": "not found"}, 404
    email = c.email
    s.delete(c); s.commit()
    log_activity(get_jwt_identity(), "delete_customer", email)
    return {"msg": "deleted"}

@flask_app.get("/api/customers/<int:cid>/details")
@jwt_required()
def customer_details(cid):
    s = SessionLocal()
    c = s.query(Customer).get(cid)
    if not c: return {"msg": "not found"}, 404
    orders = s.query(Order).filter_by(customer_id=cid).order_by(Order.order_date.desc()).all()
    total = sum(o.amount for o in orders)
    avg = (total / len(orders)) if orders else 0
    # monthly aggregation
    by_month = {}
    for o in orders:
        if not o.order_date: continue
        key = o.order_date.strftime("%Y-%m")
        by_month[key] = by_month.get(key, 0) + o.amount
    monthly = [{"month": k, "amount": round(v, 2)} for k, v in sorted(by_month.items())]
    # category breakdown
    by_cat = {}
    for o in orders:
        cat = o.product.category if o.product else "Other"
        by_cat[cat] = by_cat.get(cat, 0) + o.amount
    categories = [{"category": k, "amount": round(v, 2)} for k, v in by_cat.items()]
    timeline = [{
        "id": o.id,
        "product": o.product.name if o.product else "—",
        "category": o.product.category if o.product else "—",
        "quantity": o.quantity,
        "amount": round(o.amount, 2),
        "status": o.status,
        "order_date": o.order_date.isoformat() if o.order_date else None,
    } for o in orders]
    return {
        "customer": customer_to_dict(c, round(total, 2), len(orders)),
        "stats": {
            "total_spent": round(total, 2),
            "order_count": len(orders),
            "avg_order_value": round(avg, 2),
            "first_order": timeline[-1]["order_date"] if timeline else None,
            "last_order": timeline[0]["order_date"] if timeline else None,
        },
        "monthly": monthly,
        "categories": categories,
        "timeline": timeline,
    }

@flask_app.post("/api/customers/import-csv")
@jwt_required()
def import_customers_csv():
    import csv as _csv
    file = request.files.get("file")
    if not file:
        return {"msg": "file field required"}, 400
    try:
        text = file.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return {"msg": "file must be UTF-8 CSV"}, 400
    reader = _csv.DictReader(io.StringIO(text))
    s = SessionLocal()
    created, skipped, errors = 0, 0, []
    for i, row in enumerate(reader, start=2):
        name = (row.get("name") or "").strip()
        email = (row.get("email") or "").strip().lower()
        if not name or not email:
            errors.append(f"Row {i}: missing name/email"); continue
        if s.query(Customer).filter_by(email=email).first():
            skipped += 1; continue
        try:
            age = int(row.get("age")) if row.get("age") else None
        except (TypeError, ValueError):
            age = None
        c = Customer(
            name=name, email=email,
            phone=(row.get("phone") or "").strip() or None,
            age=age, gender=(row.get("gender") or "").strip() or None,
            city=(row.get("city") or "").strip() or None,
            country=(row.get("country") or "").strip() or None,
            segment=(row.get("segment") or "New").strip() or "New",
        )
        s.add(c); created += 1
    s.commit()
    log_activity(get_jwt_identity(), "import_csv", f"created={created} skipped={skipped}")
    return {"created": created, "skipped_duplicates": skipped, "errors": errors[:10]}

# ----- Products -----
@flask_app.get("/api/products")
@jwt_required()
def list_products():
    s = SessionLocal()
    items = s.query(Product).order_by(Product.created_at.desc()).all()
    return jsonify([{"id": p.id, "name": p.name, "category": p.category,
                     "price": p.price, "stock": p.stock} for p in items])

@flask_app.post("/api/products")
@jwt_required()
def add_product():
    s = SessionLocal()
    d = request.get_json() or {}
    if not d.get("name") or d.get("price") is None:
        return {"msg": "name and price required"}, 400
    p = Product(name=d["name"], category=d.get("category"), price=float(d["price"]), stock=int(d.get("stock", 0)))
    s.add(p); s.commit()
    return {"id": p.id, "name": p.name, "category": p.category, "price": p.price, "stock": p.stock}, 201

# ----- Orders -----
@flask_app.get("/api/orders")
@jwt_required()
def list_orders():
    s = SessionLocal()
    limit = int(request.args.get("limit", 100))
    items = s.query(Order).order_by(Order.order_date.desc()).limit(limit).all()
    return jsonify([{"id": o.id, "customer_id": o.customer_id, "product_id": o.product_id,
                     "quantity": o.quantity, "amount": o.amount, "status": o.status,
                     "order_date": o.order_date.isoformat() if o.order_date else None,
                     "customer": o.customer.name if o.customer else None,
                     "product": o.product.name if o.product else None} for o in items])

@flask_app.post("/api/orders")
@jwt_required()
def add_order():
    s = SessionLocal()
    d = request.get_json() or {}
    o = Order(customer_id=d["customer_id"], product_id=d["product_id"],
              quantity=int(d.get("quantity", 1)), amount=float(d["amount"]),
              status=d.get("status", "completed"))
    s.add(o); s.commit()
    return {"id": o.id}, 201

# ----- Machine Learning -----
def _build_features(s):
    """Return (customers, feature_matrix dict) for ML."""
    customers = s.query(Customer).all()
    totals = dict(s.query(Order.customer_id, func.sum(Order.amount)).group_by(Order.customer_id).all())
    counts = dict(s.query(Order.customer_id, func.count(Order.id)).group_by(Order.customer_id).all())
    last_dates = dict(s.query(Order.customer_id, func.max(Order.order_date)).group_by(Order.customer_id).all())
    now = datetime.now(timezone.utc)
    feats = []
    for c in customers:
        total = float(totals.get(c.id, 0.0))
        cnt = int(counts.get(c.id, 0))
        last = last_dates.get(c.id)
        if isinstance(last, str):
            try: last = datetime.fromisoformat(last)
            except Exception: last = None
        recency_days = (now - last.replace(tzinfo=timezone.utc) if last and last.tzinfo is None else now - last).days if last else 365
        avg_order = total / cnt if cnt else 0.0
        feats.append({
            "customer": c,
            "total_spent": total,
            "orders": cnt,
            "recency_days": int(recency_days),
            "avg_order": avg_order,
            "age": c.age or 30,
        })
    return feats

@flask_app.post("/api/ml/segmentation")
@jwt_required()
def ml_segmentation():
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler
    import numpy as np
    s = SessionLocal()
    feats = _build_features(s)
    if len(feats) < 5:
        return {"msg": "not enough data"}, 400
    X = np.array([[f["total_spent"], f["orders"], f["recency_days"], f["avg_order"]] for f in feats])
    Xs = StandardScaler().fit_transform(X)
    k = min(4, len(feats))
    km = KMeans(n_clusters=k, n_init=10, random_state=42).fit(Xs)
    labels = km.labels_
    # name clusters by avg total spent
    cluster_avg = {}
    for i, lbl in enumerate(labels):
        cluster_avg.setdefault(lbl, []).append(feats[i]["total_spent"])
    ordered = sorted(cluster_avg.items(), key=lambda x: -sum(x[1]) / len(x[1]))
    names = ["VIP", "Loyal", "Regular", "At Risk"]
    name_map = {lbl: names[i] if i < len(names) else f"Segment {i+1}" for i, (lbl, _) in enumerate(ordered)}
    # update customers
    segment_counts = {}
    for i, f in enumerate(feats):
        seg = name_map[labels[i]]
        f["customer"].segment = seg
        segment_counts[seg] = segment_counts.get(seg, 0) + 1
    s.commit()
    log_activity(get_jwt_identity(), "ml_segmentation", f"k={k}")
    return {"segments": [{"name": k_, "count": v} for k_, v in segment_counts.items()],
            "total": len(feats)}

@flask_app.post("/api/ml/churn")
@jwt_required()
def ml_churn():
    from sklearn.ensemble import RandomForestClassifier
    import numpy as np
    s = SessionLocal()
    feats = _build_features(s)
    if len(feats) < 10:
        return {"msg": "not enough data"}, 400
    # label: churn if recency > 90 days OR no orders
    X = np.array([[f["total_spent"], f["orders"], f["recency_days"], f["avg_order"], f["age"]] for f in feats])
    y = np.array([1 if (f["recency_days"] > 90 or f["orders"] == 0) else 0 for f in feats])
    if len(set(y)) < 2:
        proba = [0.5] * len(feats)
    else:
        clf = RandomForestClassifier(n_estimators=80, random_state=42).fit(X, y)
        proba = clf.predict_proba(X)[:, 1].tolist()
    results = []
    for f, p in zip(feats, proba):
        results.append({
            "customer_id": f["customer"].id, "name": f["customer"].name,
            "email": f["customer"].email,
            "churn_probability": round(float(p), 3),
            "risk": "High" if p > 0.7 else "Medium" if p > 0.4 else "Low",
            "recency_days": f["recency_days"], "orders": f["orders"],
        })
    results.sort(key=lambda r: -r["churn_probability"])
    high = sum(1 for r in results if r["risk"] == "High")
    medium = sum(1 for r in results if r["risk"] == "Medium")
    low = len(results) - high - medium
    log_activity(get_jwt_identity(), "ml_churn", f"{high}H/{medium}M/{low}L")
    return {"summary": {"high": high, "medium": medium, "low": low, "total": len(results)},
            "top_risk": results[:25], "all": results}

@flask_app.post("/api/ml/clv")
@jwt_required()
def ml_clv():
    from sklearn.ensemble import RandomForestRegressor
    import numpy as np
    s = SessionLocal()
    feats = _build_features(s)
    if len(feats) < 10:
        return {"msg": "not enough data"}, 400
    X = np.array([[f["orders"], f["recency_days"], f["avg_order"], f["age"]] for f in feats])
    y = np.array([f["total_spent"] for f in feats])
    reg = RandomForestRegressor(n_estimators=100, random_state=42).fit(X, y)
    # predict 12-month future CLV ~ proxy via current behavior * factor (1 + orders/10)
    predicted = reg.predict(X)
    results = []
    for f, p in zip(feats, predicted):
        boost = 1 + min(f["orders"] / 10, 1.5)
        clv = float(p) * boost
        results.append({
            "customer_id": f["customer"].id, "name": f["customer"].name,
            "email": f["customer"].email,
            "historical": round(f["total_spent"], 2),
            "predicted_clv": round(clv, 2),
            "tier": "Platinum" if clv > 5000 else "Gold" if clv > 2000 else "Silver" if clv > 500 else "Bronze",
        })
    results.sort(key=lambda r: -r["predicted_clv"])
    tiers = {}
    for r in results:
        tiers[r["tier"]] = tiers.get(r["tier"], 0) + 1
    log_activity(get_jwt_identity(), "ml_clv", "")
    return {"tiers": [{"name": k, "count": v} for k, v in tiers.items()],
            "top_customers": results[:25], "all": results}

@flask_app.post("/api/ml/purchase-prediction")
@jwt_required()
def ml_purchase_prediction():
    """Next-month sales forecast using simple linear regression on monthly totals."""
    from sklearn.linear_model import LinearRegression
    import numpy as np
    s = SessionLocal()
    rows = s.query(func.strftime("%Y-%m", Order.order_date).label("ym"),
                   func.sum(Order.amount)).group_by("ym").order_by("ym").all()
    if len(rows) < 3:
        return {"msg": "not enough history"}, 400
    months = [r[0] for r in rows]
    sales = [float(r[1] or 0) for r in rows]
    X = np.arange(len(sales)).reshape(-1, 1)
    y = np.array(sales)
    model = LinearRegression().fit(X, y)
    future = 3
    fX = np.arange(len(sales), len(sales) + future).reshape(-1, 1)
    pred = model.predict(fX).tolist()
    # next 3 months labels
    last = datetime.strptime(months[-1], "%Y-%m")
    future_labels = []
    for i in range(1, future + 1):
        y_, m_ = last.year, last.month + i
        while m_ > 12:
            m_ -= 12; y_ += 1
        future_labels.append(f"{y_:04d}-{m_:02d}")
    log_activity(get_jwt_identity(), "ml_purchase_prediction", "")
    return {
        "history": [{"month": m, "sales": round(v, 2)} for m, v in zip(months, sales)],
        "forecast": [{"month": m, "sales": round(max(v, 0), 2)} for m, v in zip(future_labels, pred)],
    }

# ----- Reports -----
def _gather_report_data(s):
    feats = _build_features(s)
    total_customers = len(feats)
    total_orders = sum(f["orders"] for f in feats)
    total_sales = sum(f["total_spent"] for f in feats)
    avg_purchase = total_sales / total_orders if total_orders else 0
    segments = {}
    for f in feats:
        seg = f["customer"].segment or "Unassigned"
        segments[seg] = segments.get(seg, 0) + 1
    # category sales
    cat_rows = s.query(Product.category, func.sum(Order.amount), func.count(Order.id))\
        .join(Order, Order.product_id == Product.id).group_by(Product.category).all()
    categories = [{"category": c or "Other", "sales": float(v or 0), "orders": int(o or 0)} for c, v, o in cat_rows]
    # top customers
    top = sorted(feats, key=lambda f: -f["total_spent"])[:10]
    top_customers = [{"name": f["customer"].name, "email": f["customer"].email,
                      "total_spent": round(f["total_spent"], 2), "orders": f["orders"],
                      "segment": f["customer"].segment} for f in top]
    # monthly
    rows = s.query(func.strftime("%Y-%m", Order.order_date), func.sum(Order.amount))\
        .group_by(func.strftime("%Y-%m", Order.order_date)).order_by(func.strftime("%Y-%m", Order.order_date)).all()
    monthly = [{"month": r[0], "sales": float(r[1] or 0)} for r in rows][-12:]
    # churn / clv quick stats
    high_risk = sum(1 for f in feats if f["recency_days"] > 90)
    return {
        "kpis": {"total_customers": total_customers, "total_orders": total_orders,
                 "total_sales": round(total_sales, 2), "avg_purchase": round(avg_purchase, 2),
                 "high_risk_customers": high_risk},
        "segments": [{"name": k, "count": v} for k, v in segments.items()],
        "categories": categories,
        "top_customers": top_customers,
        "monthly": monthly,
    }

@flask_app.post("/api/reports/generate-pdf")
@jwt_required()
def report_pdf():
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                    TableStyle, PageBreak, Image)
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.charts.piecharts import Pie
    from reportlab.graphics.charts.linecharts import HorizontalLineChart

    s = SessionLocal()
    data = _gather_report_data(s)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18*mm, rightMargin=18*mm,
                            topMargin=18*mm, bottomMargin=18*mm)
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], textColor=colors.HexColor("#2563EB"), fontSize=24)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=colors.HexColor("#1E293B"))
    body = styles["BodyText"]
    story = []
    story.append(Paragraph("Buylytics — Customer Analytics Report", h1))
    story.append(Paragraph(datetime.now().strftime("Generated on %B %d, %Y at %H:%M"), body))
    story.append(Spacer(1, 12))

    # Executive summary KPIs
    k = data["kpis"]
    story.append(Paragraph("Executive Summary", h2))
    kpi_table = Table([
        ["Total Customers", "Total Orders", "Total Sales", "Avg Purchase", "High-Risk"],
        [str(k["total_customers"]), str(k["total_orders"]), f"${k['total_sales']:,.2f}",
         f"${k['avg_purchase']:,.2f}", str(k["high_risk_customers"])],
    ], colWidths=[35*mm]*5)
    kpi_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563EB")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F1F5F9")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("FONTSIZE", (0, 1), (-1, 1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(kpi_table)
    story.append(Spacer(1, 18))

    # Monthly sales chart
    if data["monthly"]:
        story.append(Paragraph("Monthly Sales Trend", h2))
        d = Drawing(450, 180)
        chart = HorizontalLineChart()
        chart.x = 40; chart.y = 20; chart.height = 130; chart.width = 380
        chart.data = [[m["sales"] for m in data["monthly"]]]
        chart.categoryAxis.categoryNames = [m["month"][-2:] for m in data["monthly"]]
        chart.lines[0].strokeColor = colors.HexColor("#2563EB")
        chart.lines[0].strokeWidth = 2
        d.add(chart)
        story.append(d)
        story.append(Spacer(1, 12))

    # Segments
    story.append(Paragraph("Customer Segmentation", h2))
    if data["segments"]:
        seg_table = Table([["Segment", "Customers"]] + [[s_["name"], s_["count"]] for s_ in data["segments"]],
                          colWidths=[80*mm, 40*mm])
        seg_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        story.append(seg_table)
        # pie
        d2 = Drawing(400, 200)
        pie = Pie()
        pie.x = 130; pie.y = 30; pie.width = 140; pie.height = 140
        pie.data = [s_["count"] for s_ in data["segments"]]
        pie.labels = [s_["name"] for s_ in data["segments"]]
        pie.slices.strokeColor = colors.white
        palette = ["#2563EB", "#10B981", "#F59E0B", "#EF4444", "#8B5CF6"]
        for i in range(len(pie.data)):
            pie.slices[i].fillColor = colors.HexColor(palette[i % len(palette)])
        d2.add(pie)
        story.append(d2)
    story.append(Spacer(1, 12))

    # Category sales
    story.append(PageBreak())
    story.append(Paragraph("Sales by Category", h2))
    if data["categories"]:
        cat_table = Table([["Category", "Orders", "Sales"]] +
                          [[c["category"], c["orders"], f"${c['sales']:,.2f}"] for c in data["categories"]],
                          colWidths=[70*mm, 40*mm, 50*mm])
        cat_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#10B981")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        story.append(cat_table)
        story.append(Spacer(1, 16))
        d3 = Drawing(450, 200)
        bc = VerticalBarChart()
        bc.x = 50; bc.y = 30; bc.height = 140; bc.width = 380
        bc.data = [[c["sales"] for c in data["categories"]]]
        bc.categoryAxis.categoryNames = [c["category"][:10] for c in data["categories"]]
        bc.bars[0].fillColor = colors.HexColor("#10B981")
        d3.add(bc)
        story.append(d3)
    story.append(Spacer(1, 16))

    # Top customers
    story.append(Paragraph("Top Customers (CLV Insights)", h2))
    if data["top_customers"]:
        tc = Table([["Name", "Email", "Orders", "Total Spent", "Segment"]] +
                   [[c["name"], c["email"], c["orders"], f"${c['total_spent']:,.2f}", c["segment"] or "-"]
                    for c in data["top_customers"]],
                   colWidths=[35*mm, 55*mm, 18*mm, 28*mm, 24*mm])
        tc.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#8B5CF6")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        story.append(tc)

    story.append(Spacer(1, 16))
    story.append(Paragraph("Business Recommendations", h2))
    recs = [
        f"Focus retention campaigns on {k['high_risk_customers']} high-risk customers (no purchase in 90+ days).",
        "Invest more inventory in top-performing categories shown above.",
        "Reward Platinum / VIP segments with loyalty perks to maximize Customer Lifetime Value.",
        "Onboard new customers with welcome offers to convert them into Loyal segment.",
    ]
    for r in recs:
        story.append(Paragraph(f"• {r}", body))

    doc.build(story)
    buf.seek(0)
    log_activity(get_jwt_identity(), "report_pdf", "")
    return send_file(buf, mimetype="application/pdf", as_attachment=True,
                     download_name=f"buylytics_report_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf")

@flask_app.post("/api/reports/generate-excel")
@jwt_required()
def report_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference

    s = SessionLocal()
    data = _gather_report_data(s)
    wb = Workbook()

    header_fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=12)
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def style_header(ws, ncols, row=1):
        for col in range(1, ncols + 1):
            cell = ws.cell(row=row, column=col)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
            cell.border = border

    # Summary
    ws = wb.active; ws.title = "Executive Summary"
    ws["A1"] = "Buylytics — Customer Analytics Executive Report"
    ws["A1"].font = Font(size=18, bold=True, color="2563EB")
    ws["A2"] = datetime.now().strftime("Generated on %B %d, %Y %H:%M")
    ws["A4"] = "KPI"; ws["B4"] = "Value"
    style_header(ws, 2, row=4)
    rows = [
        ("Total Customers", data["kpis"]["total_customers"]),
        ("Total Orders", data["kpis"]["total_orders"]),
        ("Total Sales", f"${data['kpis']['total_sales']:,.2f}"),
        ("Average Purchase", f"${data['kpis']['avg_purchase']:,.2f}"),
        ("High-Risk Customers", data["kpis"]["high_risk_customers"]),
    ]
    for i, (k_, v) in enumerate(rows, start=5):
        ws.cell(row=i, column=1, value=k_).font = Font(bold=True)
        ws.cell(row=i, column=2, value=v)
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 25

    # Monthly sheet with chart
    ws2 = wb.create_sheet("Monthly Sales")
    ws2.append(["Month", "Sales"])
    style_header(ws2, 2)
    for m in data["monthly"]:
        ws2.append([m["month"], m["sales"]])
    if data["monthly"]:
        chart = LineChart(); chart.title = "Monthly Sales Trend"; chart.style = 12
        chart.x_axis.title = "Month"; chart.y_axis.title = "Sales ($)"
        chart.add_data(Reference(ws2, min_col=2, min_row=1, max_row=len(data["monthly"]) + 1), titles_from_data=True)
        chart.set_categories(Reference(ws2, min_col=1, min_row=2, max_row=len(data["monthly"]) + 1))
        ws2.add_chart(chart, "D2")
    ws2.column_dimensions["A"].width = 14
    ws2.column_dimensions["B"].width = 16

    # Segmentation
    ws3 = wb.create_sheet("Segmentation")
    ws3.append(["Segment", "Customers"]); style_header(ws3, 2)
    for seg in data["segments"]: ws3.append([seg["name"], seg["count"]])
    if data["segments"]:
        pc = PieChart(); pc.title = "Customer Segments"
        pc.add_data(Reference(ws3, min_col=2, min_row=1, max_row=len(data["segments"]) + 1), titles_from_data=True)
        pc.set_categories(Reference(ws3, min_col=1, min_row=2, max_row=len(data["segments"]) + 1))
        ws3.add_chart(pc, "D2")
    ws3.column_dimensions["A"].width = 18

    # Categories
    ws4 = wb.create_sheet("Categories")
    ws4.append(["Category", "Orders", "Sales"]); style_header(ws4, 3)
    for c in data["categories"]: ws4.append([c["category"], c["orders"], c["sales"]])
    if data["categories"]:
        bc = BarChart(); bc.title = "Sales by Category"
        bc.add_data(Reference(ws4, min_col=3, min_row=1, max_row=len(data["categories"]) + 1), titles_from_data=True)
        bc.set_categories(Reference(ws4, min_col=1, min_row=2, max_row=len(data["categories"]) + 1))
        ws4.add_chart(bc, "E2")
    ws4.column_dimensions["A"].width = 18

    # Top customers
    ws5 = wb.create_sheet("Top Customers")
    ws5.append(["Name", "Email", "Orders", "Total Spent", "Segment"]); style_header(ws5, 5)
    for c in data["top_customers"]:
        ws5.append([c["name"], c["email"], c["orders"], c["total_spent"], c["segment"]])
    for col_letter, w in zip("ABCDE", [25, 32, 10, 16, 16]):
        ws5.column_dimensions[col_letter].width = w

    # Recommendations
    ws6 = wb.create_sheet("Recommendations")
    ws6.append(["Business Recommendations"]); style_header(ws6, 1)
    recs = [
        f"Focus retention campaigns on {data['kpis']['high_risk_customers']} high-risk customers (90+ days inactive).",
        "Invest in inventory of top-performing categories.",
        "Reward Platinum / VIP segments with loyalty perks.",
        "Onboard new customers with welcome offers.",
    ]
    for r in recs: ws6.append([r])
    ws6.column_dimensions["A"].width = 80

    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    log_activity(get_jwt_identity(), "report_excel", "")
    return send_file(buf, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     as_attachment=True,
                     download_name=f"buylytics_report_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx")

# ----- Admin -----
@flask_app.get("/api/admin/users")
@admin_required
def admin_users():
    s = SessionLocal()
    users = s.query(User).order_by(User.created_at.desc()).all()
    return jsonify([{"id": u.id, "name": u.name, "email": u.email,
                     "role": u.role, "created_at": u.created_at.isoformat() if u.created_at else None}
                    for u in users])

@flask_app.delete("/api/admin/users/<int:uid>")
@admin_required
def admin_delete_user(uid):
    s = SessionLocal()
    u = s.query(User).get(uid)
    if not u: return {"msg": "not found"}, 404
    if u.email == get_jwt_identity(): return {"msg": "cannot delete self"}, 400
    s.delete(u); s.commit()
    return {"msg": "deleted"}

@flask_app.put("/api/admin/users/<int:uid>/role")
@admin_required
def admin_set_role(uid):
    s = SessionLocal()
    u = s.query(User).get(uid)
    if not u: return {"msg": "not found"}, 404
    d = request.get_json() or {}
    u.role = d.get("role", u.role)
    s.commit()
    return {"id": u.id, "role": u.role}

@flask_app.get("/api/admin/activity-logs")
@admin_required
def admin_activity_logs():
    s = SessionLocal()
    items = s.query(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(200).all()
    return jsonify([{"id": l.id, "user_email": l.user_email, "action": l.action,
                     "detail": l.detail, "created_at": l.created_at.isoformat() if l.created_at else None}
                    for l in items])

@flask_app.get("/api/admin/stats")
@admin_required
def admin_stats():
    s = SessionLocal()
    return {
        "users": s.query(User).count(),
        "admins": s.query(User).filter_by(role="admin").count(),
        "customers": s.query(Customer).count(),
        "orders": s.query(Order).count(),
        "products": s.query(Product).count(),
        "logs": s.query(ActivityLog).count(),
    }

# ----- Seed default admin if missing -----
def ensure_default_admin():
    s = SessionLocal()
    try:
        if not s.query(User).filter_by(email="admin@buylytics.com").first():
            s.add(User(name="Admin", email="admin@buylytics.com",
                       password_hash=hash_password("Admin@123"), role="admin"))
        if not s.query(User).filter_by(email="user@buylytics.com").first():
            s.add(User(name="Test User", email="user@buylytics.com",
                       password_hash=hash_password("User@123"), role="user"))
        s.commit()
    finally:
        s.close()

ensure_default_admin()

# Expose ASGI-wrapped app for uvicorn (supervisor runs `uvicorn server:app`)
app = WsgiToAsgi(flask_app)
