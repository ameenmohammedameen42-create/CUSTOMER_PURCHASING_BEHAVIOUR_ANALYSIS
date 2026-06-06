"""Shared utilities: password hashing, activity logging, admin decorator."""
from functools import wraps
import bcrypt
from flask import jsonify
from flask_jwt_extended import jwt_required, get_jwt

from db import SessionFactory, ActivityLog


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), h.encode())
    except Exception:
        return False


def log_activity(email, action, detail=""):
    """Independent session so we don't disturb the request-scoped session."""
    s = SessionFactory()
    try:
        s.add(ActivityLog(user_email=email, action=action, detail=detail))
        s.commit()
    finally:
        s.close()


def admin_required(fn):
    @wraps(fn)
    @jwt_required()
    def wrapper(*a, **kw):
        if get_jwt().get("role") != "admin":
            return jsonify({"msg": "admin only"}), 403
        return fn(*a, **kw)
    return wrapper


def customer_to_dict(c, total_spent=None, order_count=None):
    return {
        "id": c.id, "name": c.name, "email": c.email, "phone": c.phone,
        "age": c.age, "gender": c.gender, "city": c.city, "country": c.country,
        "segment": c.segment,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "total_spent": total_spent, "order_count": order_count,
    }
