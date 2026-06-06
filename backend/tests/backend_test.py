"""Buylytics Backend API pytest suite."""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://customer-insights-62.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"

ADMIN = {"email": "admin@buylytics.com", "password": "Admin@123"}
USER = {"email": "user@buylytics.com", "password": "User@123"}


@pytest.fixture(scope="session")
def admin_token():
    r = requests.post(f"{API}/login", json=ADMIN, timeout=30)
    assert r.status_code == 200, r.text
    return r.json().get("access_token") or r.json().get("token")


@pytest.fixture(scope="session")
def user_token():
    r = requests.post(f"{API}/login", json=USER, timeout=30)
    assert r.status_code == 200, r.text
    return r.json().get("access_token") or r.json().get("token")


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


# Health
def test_health():
    r = requests.get(f"{API}/health", timeout=15)
    assert r.status_code == 200
    assert r.json().get("status") == "healthy"


# Auth
def test_login_admin():
    r = requests.post(f"{API}/login", json=ADMIN, timeout=15)
    assert r.status_code == 200
    data = r.json()
    assert "access_token" in data or "token" in data
    assert data["user"]["role"] == "admin"


def test_login_user():
    r = requests.post(f"{API}/login", json=USER, timeout=15)
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "user"


def test_login_wrong_password():
    r = requests.post(f"{API}/login", json={"email": ADMIN["email"], "password": "wrong"}, timeout=15)
    assert r.status_code == 401


def test_register_new_user():
    import time
    email = f"TEST_{int(time.time())}@example.com"
    r = requests.post(f"{API}/register", json={"email": email, "password": "Test@123", "name": "Test"}, timeout=15)
    assert r.status_code == 200, r.text


# Dashboard
def test_dashboard_analytics(admin_token):
    r = requests.get(f"{API}/analytics/dashboard", headers=H(admin_token), timeout=30)
    assert r.status_code == 200
    d = r.json()
    assert d["kpis"]["total_customers"] >= 150
    assert d["kpis"]["total_orders"] >= 750
    assert d["kpis"]["total_sales"] > 0
    assert len(d.get("monthly_sales", [])) > 0
    assert len(d.get("recent_customers", [])) > 0


# Customers CRUD
def test_customers_list(admin_token):
    r = requests.get(f"{API}/customers", headers=H(admin_token), timeout=30)
    assert r.status_code == 200
    items = r.json()
    if isinstance(items, dict):
        items = items.get("customers", items.get("data", []))
    assert len(items) >= 150
    sample = items[0]
    assert "total_spent" in sample
    assert "order_count" in sample


def test_customer_crud(admin_token):
    payload = {"name": "TEST_Cust", "email": "TEST_cust1@example.com", "phone": "1234567890", "address": "x"}
    c = requests.post(f"{API}/customers", json=payload, headers=H(admin_token), timeout=15)
    assert c.status_code in (200, 201), c.text
    cid = c.json().get("id") or c.json().get("customer", {}).get("id")
    assert cid
    u = requests.put(f"{API}/customers/{cid}", json={"name": "TEST_Cust2"}, headers=H(admin_token), timeout=15)
    assert u.status_code == 200
    d = requests.delete(f"{API}/customers/{cid}", headers=H(admin_token), timeout=15)
    assert d.status_code in (200, 204)


# ML
def test_ml_segmentation(admin_token):
    r = requests.post(f"{API}/ml/segmentation", headers=H(admin_token), timeout=60)
    assert r.status_code == 200
    assert "segments" in r.json()


def test_ml_churn(admin_token):
    r = requests.post(f"{API}/ml/churn", headers=H(admin_token), timeout=60)
    assert r.status_code == 200
    d = r.json()
    assert d["summary"]["total"] >= 150


def test_ml_clv(admin_token):
    r = requests.post(f"{API}/ml/clv", headers=H(admin_token), timeout=60)
    assert r.status_code == 200
    d = r.json()
    assert "tiers" in d
    assert "top_customers" in d


def test_ml_purchase_prediction(admin_token):
    r = requests.post(f"{API}/ml/purchase-prediction", headers=H(admin_token), timeout=60)
    assert r.status_code == 200
    d = r.json()
    assert "history" in d
    assert "forecast" in d
    assert len(d["forecast"]) >= 3


# Reports
def test_report_pdf(admin_token):
    r = requests.post(f"{API}/reports/generate-pdf", headers=H(admin_token), timeout=60)
    assert r.status_code == 200
    assert "pdf" in r.headers.get("content-type", "").lower()
    assert r.content[:4] == b"%PDF"


def test_report_excel(admin_token):
    r = requests.post(f"{API}/reports/generate-excel", headers=H(admin_token), timeout=60)
    assert r.status_code == 200
    ct = r.headers.get("content-type", "").lower()
    assert "sheet" in ct or "excel" in ct or "xlsx" in ct or "openxml" in ct


# Admin
def test_admin_users_admin(admin_token):
    r = requests.get(f"{API}/admin/users", headers=H(admin_token), timeout=15)
    assert r.status_code == 200


def test_admin_users_forbidden_for_user(user_token):
    r = requests.get(f"{API}/admin/users", headers=H(user_token), timeout=15)
    assert r.status_code == 403


def test_admin_activity_logs(admin_token):
    r = requests.get(f"{API}/admin/activity-logs", headers=H(admin_token), timeout=15)
    assert r.status_code == 200


def test_admin_stats(admin_token):
    r = requests.get(f"{API}/admin/stats", headers=H(admin_token), timeout=15)
    assert r.status_code == 200
