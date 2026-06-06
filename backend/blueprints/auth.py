"""Authentication and password reset routes."""
import secrets
from datetime import datetime, timezone, timedelta

from flask import Blueprint, request
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity

from db import SessionLocal, User, PasswordReset
from utils import hash_password, verify_password, log_activity

bp = Blueprint("auth", __name__)


@bp.get("/health")
def health():
    return {"status": "healthy", "message": "Customer Analytics API is running"}


@bp.post("/register")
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


@bp.post("/login")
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


@bp.post("/logout")
@jwt_required()
def logout():
    log_activity(get_jwt_identity(), "logout", "")
    return {"msg": "logged out"}


@bp.get("/me")
@jwt_required()
def me():
    email = get_jwt_identity()
    s = SessionLocal()
    u = s.query(User).filter_by(email=email).first()
    if not u:
        return {"msg": "not found"}, 404
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role}


@bp.post("/password-reset/request")
def password_reset_request():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    if not email:
        return {"msg": "email required"}, 400
    s = SessionLocal()
    u = s.query(User).filter_by(email=email).first()
    if not u:
        return {"msg": "If the email is registered, a reset token has been issued.", "token": None}
    token = secrets.token_urlsafe(24)
    pr = PasswordReset(user_id=u.id, token=token,
                       expires_at=datetime.now(timezone.utc) + timedelta(minutes=30))
    s.add(pr); s.commit()
    log_activity(email, "password_reset_request", "")
    return {"msg": "Reset token issued (demo mode — token returned in response).",
            "token": token, "expires_in_minutes": 30}


@bp.post("/password-reset/confirm")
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
