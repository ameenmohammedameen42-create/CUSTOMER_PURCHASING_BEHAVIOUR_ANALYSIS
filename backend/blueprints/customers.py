"""Customer + Product + Order CRUD, analytics, CSV import, customer detail."""
import io
import csv as _csv

from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import func, asc, desc

from db import SessionLocal, Customer, Product, Order
from utils import log_activity, customer_to_dict

bp = Blueprint("customers", __name__)

SORTABLE_FIELDS = {
    "name": Customer.name,
    "email": Customer.email,
    "age": Customer.age,
    "city": Customer.city,
    "segment": Customer.segment,
    "created_at": Customer.created_at,
}


# ---------- Analytics dashboard ----------
@bp.get("/analytics/dashboard")
@jwt_required()
def dashboard():
    s = SessionLocal()
    total_customers = s.query(Customer).count()
    total_orders = s.query(Order).count()
    total_sales = float(s.query(func.coalesce(func.sum(Order.amount), 0.0)).scalar() or 0.0)
    avg_purchase = (total_sales / total_orders) if total_orders else 0.0

    rows = s.query(
        func.strftime("%Y-%m", Order.order_date).label("ym"),
        func.sum(Order.amount), func.count(Order.id)
    ).group_by("ym").order_by("ym").all()
    monthly = [{"month": r[0], "sales": float(r[1] or 0), "orders": int(r[2] or 0)} for r in rows][-12:]

    buckets = {"18-25": 0, "26-35": 0, "36-45": 0, "46-55": 0, "56+": 0}
    for (age,) in s.query(Customer.age).all():
        if age is None: continue
        if age <= 25: buckets["18-25"] += 1
        elif age <= 35: buckets["26-35"] += 1
        elif age <= 45: buckets["36-45"] += 1
        elif age <= 55: buckets["46-55"] += 1
        else: buckets["56+"] += 1
    age_dist = [{"range": k, "count": v} for k, v in buckets.items()]

    cat_rows = s.query(Product.category, func.sum(Order.amount)).join(Order, Order.product_id == Product.id)\
        .group_by(Product.category).all()
    categories = [{"category": c or "Other", "sales": float(v or 0)} for c, v in cat_rows]

    recents = s.query(Customer).order_by(Customer.created_at.desc()).limit(8).all()
    recent_list = [{"id": c.id, "name": c.name, "email": c.email, "city": c.city,
                    "segment": c.segment,
                    "created_at": c.created_at.isoformat() if c.created_at else None}
                   for c in recents]

    top_rows = s.query(Product.name, func.sum(Order.amount), func.count(Order.id))\
        .join(Order, Order.product_id == Product.id)\
        .group_by(Product.id).order_by(func.sum(Order.amount).desc()).limit(5).all()
    top_products = [{"name": n, "sales": float(sv or 0), "orders": int(o or 0)} for n, sv, o in top_rows]

    return {
        "kpis": {
            "total_customers": total_customers, "total_orders": total_orders,
            "total_sales": round(total_sales, 2), "avg_purchase": round(avg_purchase, 2),
        },
        "monthly_sales": monthly, "age_distribution": age_dist,
        "category_sales": categories, "recent_customers": recent_list,
        "top_products": top_products,
    }


# ---------- Customers list with pagination + sorting ----------
@bp.get("/customers")
@jwt_required()
def list_customers():
    s = SessionLocal()
    q = (request.args.get("q") or "").strip().lower()
    segment = (request.args.get("segment") or "").strip()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError: page = 1
    try:
        page_size = min(200, max(1, int(request.args.get("page_size", 25))))
    except ValueError: page_size = 25
    sort = (request.args.get("sort") or "created_at").strip()
    order = (request.args.get("order") or "desc").strip().lower()

    query = s.query(Customer)
    if q:
        query = query.filter(
            (func.lower(Customer.name).like(f"%{q}%"))
            | (func.lower(Customer.email).like(f"%{q}%"))
            | (func.lower(Customer.city).like(f"%{q}%"))
        )
    if segment:
        query = query.filter(Customer.segment == segment)

    total = query.count()
    sort_col = SORTABLE_FIELDS.get(sort, Customer.created_at)
    query = query.order_by(asc(sort_col) if order == "asc" else desc(sort_col))
    customers = query.offset((page - 1) * page_size).limit(page_size).all()

    # totals (overall maps; cheap on small datasets)
    totals = dict(s.query(Order.customer_id, func.sum(Order.amount)).group_by(Order.customer_id).all())
    counts = dict(s.query(Order.customer_id, func.count(Order.id)).group_by(Order.customer_id).all())
    items = [customer_to_dict(c, float(totals.get(c.id, 0.0)), int(counts.get(c.id, 0))) for c in customers]
    total_pages = (total + page_size - 1) // page_size if total else 1
    return jsonify({
        "items": items, "total": total, "page": page,
        "page_size": page_size, "total_pages": total_pages,
        "sort": sort, "order": order,
    })


@bp.post("/customers")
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


@bp.put("/customers/<int:cid>")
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


@bp.delete("/customers/<int:cid>")
@jwt_required()
def delete_customer(cid):
    s = SessionLocal()
    c = s.query(Customer).get(cid)
    if not c: return {"msg": "not found"}, 404
    email = c.email
    s.delete(c); s.commit()
    log_activity(get_jwt_identity(), "delete_customer", email)
    return {"msg": "deleted"}


@bp.get("/customers/<int:cid>/details")
@jwt_required()
def customer_details(cid):
    s = SessionLocal()
    c = s.query(Customer).get(cid)
    if not c: return {"msg": "not found"}, 404
    orders = s.query(Order).filter_by(customer_id=cid).order_by(Order.order_date.desc()).all()
    total = sum(o.amount for o in orders)
    avg = (total / len(orders)) if orders else 0
    by_month = {}
    for o in orders:
        if not o.order_date: continue
        key = o.order_date.strftime("%Y-%m")
        by_month[key] = by_month.get(key, 0) + o.amount
    monthly = [{"month": k, "amount": round(v, 2)} for k, v in sorted(by_month.items())]
    by_cat = {}
    for o in orders:
        cat = o.product.category if o.product else "Other"
        by_cat[cat] = by_cat.get(cat, 0) + o.amount
    categories = [{"category": k, "amount": round(v, 2)} for k, v in by_cat.items()]
    timeline = [{
        "id": o.id,
        "product": o.product.name if o.product else "—",
        "category": o.product.category if o.product else "—",
        "quantity": o.quantity, "amount": round(o.amount, 2),
        "status": o.status,
        "order_date": o.order_date.isoformat() if o.order_date else None,
    } for o in orders]
    return {
        "customer": customer_to_dict(c, round(total, 2), len(orders)),
        "stats": {
            "total_spent": round(total, 2), "order_count": len(orders),
            "avg_order_value": round(avg, 2),
            "first_order": timeline[-1]["order_date"] if timeline else None,
            "last_order": timeline[0]["order_date"] if timeline else None,
        },
        "monthly": monthly, "categories": categories, "timeline": timeline,
    }


@bp.post("/customers/import-csv")
@jwt_required()
def import_customers_csv():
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


# ---------- Products ----------
@bp.get("/products")
@jwt_required()
def list_products():
    s = SessionLocal()
    items = s.query(Product).order_by(Product.created_at.desc()).all()
    return jsonify([{"id": p.id, "name": p.name, "category": p.category,
                     "price": p.price, "stock": p.stock} for p in items])


@bp.post("/products")
@jwt_required()
def add_product():
    s = SessionLocal()
    d = request.get_json() or {}
    if not d.get("name") or d.get("price") is None:
        return {"msg": "name and price required"}, 400
    p = Product(name=d["name"], category=d.get("category"),
                price=float(d["price"]), stock=int(d.get("stock", 0)))
    s.add(p); s.commit()
    return {"id": p.id, "name": p.name, "category": p.category, "price": p.price, "stock": p.stock}, 201


# ---------- Orders ----------
@bp.get("/orders")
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


@bp.post("/orders")
@jwt_required()
def add_order():
    s = SessionLocal()
    d = request.get_json() or {}
    o = Order(customer_id=d["customer_id"], product_id=d["product_id"],
              quantity=int(d.get("quantity", 1)), amount=float(d["amount"]),
              status=d.get("status", "completed"))
    s.add(o); s.commit()
    return {"id": o.id}, 201
