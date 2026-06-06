"""Admin-only routes."""
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity

from db import SessionLocal, User, Customer, Product, Order, ActivityLog
from utils import admin_required

bp = Blueprint("admin", __name__)


@bp.get("/users")
@admin_required
def admin_users():
    s = SessionLocal()
    users = s.query(User).order_by(User.created_at.desc()).all()
    return jsonify([{"id": u.id, "name": u.name, "email": u.email, "role": u.role,
                     "created_at": u.created_at.isoformat() if u.created_at else None} for u in users])


@bp.delete("/users/<int:uid>")
@admin_required
def admin_delete_user(uid):
    s = SessionLocal()
    u = s.query(User).get(uid)
    if not u: return {"msg": "not found"}, 404
    if u.email == get_jwt_identity(): return {"msg": "cannot delete self"}, 400
    s.delete(u); s.commit()
    return {"msg": "deleted"}


@bp.put("/users/<int:uid>/role")
@admin_required
def admin_set_role(uid):
    s = SessionLocal()
    u = s.query(User).get(uid)
    if not u: return {"msg": "not found"}, 404
    d = request.get_json() or {}
    u.role = d.get("role", u.role)
    s.commit()
    return {"id": u.id, "role": u.role}


@bp.get("/activity-logs")
@admin_required
def admin_activity_logs():
    s = SessionLocal()
    items = s.query(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(200).all()
    return jsonify([{"id": l.id, "user_email": l.user_email, "action": l.action,
                     "detail": l.detail,
                     "created_at": l.created_at.isoformat() if l.created_at else None} for l in items])


@bp.get("/stats")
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
