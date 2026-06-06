"""Regression + new pagination/sorting after blueprint refactor (iteration 3)."""
import os, io, time, requests, pytest

BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE}/api"
ADMIN = {"email": "admin@buylytics.com", "password": "Admin@123"}
USER = {"email": "user@buylytics.com", "password": "User@123"}


def H(t): return {"Authorization": f"Bearer {t}"}


@pytest.fixture(scope="module")
def admin_tok():
    r = requests.post(f"{API}/login", json=ADMIN, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def user_tok():
    r = requests.post(f"{API}/login", json=USER, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


# ---------- REGRESSION: auth ----------
def test_health():
    r = requests.get(f"{API}/health", timeout=10)
    assert r.status_code == 200
    assert r.json().get("status") == "healthy"


def test_login_admin(admin_tok):
    assert isinstance(admin_tok, str) and len(admin_tok) > 10


def test_login_user(user_tok):
    assert isinstance(user_tok, str)


def test_register_and_me_logout():
    ts = int(time.time())
    email = f"test_reg_{ts}@ex.com"
    r = requests.post(f"{API}/register",
                      json={"email": email, "password": "Pwd@1234", "name": "Test Reg"}, timeout=15)
    assert r.status_code in (200, 201), r.text
    tok = r.json().get("access_token")
    assert tok
    me = requests.get(f"{API}/me", headers=H(tok), timeout=10)
    assert me.status_code == 200
    assert me.json().get("email") == email
    lo = requests.post(f"{API}/logout", headers=H(tok), timeout=10)
    assert lo.status_code == 200


# ---------- REGRESSION: analytics ----------
def test_analytics_dashboard(admin_tok):
    r = requests.get(f"{API}/analytics/dashboard", headers=H(admin_tok), timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    k = d.get("kpis", d)
    assert int(k.get("total_customers", 0)) >= 150
    assert int(k.get("total_orders", 0)) == 750


# ---------- NEW: pagination ----------
def test_customers_pagination_basic(admin_tok):
    r = requests.get(f"{API}/customers?page=1&page_size=10", headers=H(admin_tok), timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("items", "total", "page", "page_size", "total_pages", "sort", "order"):
        assert k in d, f"missing {k} in {list(d.keys())}"
    assert d["page"] == 1 and d["page_size"] == 10
    assert len(d["items"]) <= 10
    assert d["total"] >= 150


def test_customers_pagination_page2_differs(admin_tok):
    r1 = requests.get(f"{API}/customers?page=1&page_size=10&sort=id&order=asc",
                      headers=H(admin_tok), timeout=15).json()
    r2 = requests.get(f"{API}/customers?page=2&page_size=10&sort=id&order=asc",
                      headers=H(admin_tok), timeout=15).json()
    ids1 = [c["id"] for c in r1["items"]]
    ids2 = [c["id"] for c in r2["items"]]
    assert ids1 and ids2 and not set(ids1) & set(ids2)


def test_customers_page_over_total_empty(admin_tok):
    r = requests.get(f"{API}/customers?page=9999&page_size=10", headers=H(admin_tok), timeout=15)
    assert r.status_code == 200
    assert r.json()["items"] == []


# ---------- NEW: sorting ----------
@pytest.mark.parametrize("col", ["name", "age", "city", "segment", "email"])
def test_customers_sort_columns(admin_tok, col):
    r = requests.get(f"{API}/customers?sort={col}&order=asc&page=1&page_size=20",
                     headers=H(admin_tok), timeout=15)
    assert r.status_code == 200, f"{col}: {r.text}"


def test_customers_sort_name_asc_then_desc(admin_tok):
    asc = requests.get(f"{API}/customers?sort=name&order=asc&page=1&page_size=10",
                       headers=H(admin_tok), timeout=15).json()
    desc = requests.get(f"{API}/customers?sort=name&order=desc&page=1&page_size=10",
                        headers=H(admin_tok), timeout=15).json()
    asc_names = [c["name"] for c in asc["items"]]
    desc_names = [c["name"] for c in desc["items"]]
    assert asc_names == sorted(asc_names, key=lambda s: s.lower())
    assert desc_names == sorted(desc_names, key=lambda s: s.lower(), reverse=True)


def test_customers_filter_with_pagination(admin_tok):
    r = requests.get(f"{API}/customers?q=admin&segment=VIP&page=1&page_size=10",
                     headers=H(admin_tok), timeout=15)
    assert r.status_code == 200
    d = r.json()
    assert "items" in d and "total" in d


# ---------- REGRESSION: customer details + CSV ----------
def test_customer_details(admin_tok):
    r = requests.get(f"{API}/customers/1/details", headers=H(admin_tok), timeout=15)
    assert r.status_code == 200
    for k in ("customer", "stats", "monthly", "categories", "timeline"):
        assert k in r.json()


def test_csv_import(admin_tok):
    ts = int(time.time())
    csv = f"name,email,phone,age,gender,city,country,segment\nTEST_R3_{ts},test_r3_{ts}@ex.com,1,30,M,NY,US,New\n"
    files = {"file": (f"r3_{ts}.csv", csv, "text/csv")}
    r = requests.post(f"{API}/customers/import-csv", headers=H(admin_tok), files=files, timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.get("created", 0) >= 1


# ---------- ML ----------
@pytest.mark.parametrize("ep", ["segmentation", "churn", "clv", "purchase-prediction"])
def test_ml_endpoints(admin_tok, ep):
    r = requests.post(f"{API}/ml/{ep}", headers=H(admin_tok), json={}, timeout=60)
    assert r.status_code == 200, f"{ep}: {r.text[:200]}"


# ---------- Reports ----------
def test_reports_pdf(admin_tok):
    r = requests.post(f"{API}/reports/generate-pdf", headers=H(admin_tok), json={}, timeout=60)
    assert r.status_code == 200, r.text[:200]
    assert "application/pdf" in r.headers.get("content-type", "")


def test_reports_excel(admin_tok):
    r = requests.post(f"{API}/reports/generate-excel", headers=H(admin_tok), json={}, timeout=60)
    assert r.status_code == 200, r.text[:200]
    ct = r.headers.get("content-type", "")
    assert "spreadsheet" in ct or "xlsx" in ct or "officedocument" in ct


# ---------- Admin endpoints ----------
def test_admin_users(admin_tok):
    r = requests.get(f"{API}/admin/users", headers=H(admin_tok), timeout=15)
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, (list, dict))


def test_admin_activity_logs(admin_tok):
    r = requests.get(f"{API}/admin/activity-logs", headers=H(admin_tok), timeout=15)
    assert r.status_code == 200


def test_admin_stats(admin_tok):
    r = requests.get(f"{API}/admin/stats", headers=H(admin_tok), timeout=15)
    assert r.status_code == 200


def test_admin_role_update_and_revert(admin_tok):
    # find non-admin user
    users = requests.get(f"{API}/admin/users", headers=H(admin_tok), timeout=15).json()
    lst = users if isinstance(users, list) else users.get("users", users.get("items", []))
    target = next((u for u in lst if u.get("email") == USER["email"]), None)
    assert target, "user@buylytics.com not found"
    uid = target["id"]
    r = requests.put(f"{API}/admin/users/{uid}/role",
                     headers=H(admin_tok), json={"role": "admin"}, timeout=15)
    assert r.status_code == 200, r.text
    # revert
    r2 = requests.put(f"{API}/admin/users/{uid}/role",
                      headers=H(admin_tok), json={"role": "user"}, timeout=15)
    assert r2.status_code == 200


# ---------- Admin gating ----------
@pytest.mark.parametrize("path", [
    "/admin/users", "/admin/activity-logs", "/admin/stats"
])
def test_admin_gating_non_admin_403(user_tok, path):
    r = requests.get(f"{API}{path}", headers=H(user_tok), timeout=10)
    assert r.status_code == 403, f"{path} returned {r.status_code}"


# ---------- Password reset (smoke + restore) ----------
def test_password_reset_smoke_restore():
    r = requests.post(f"{API}/password-reset/request", json={"email": USER["email"]}, timeout=15)
    assert r.status_code == 200
    tok = r.json().get("token")
    assert tok
    r2 = requests.post(f"{API}/password-reset/confirm",
                       json={"token": tok, "new_password": "Temp@9999"}, timeout=15)
    assert r2.status_code == 200
    r3 = requests.post(f"{API}/login",
                       json={"email": USER["email"], "password": "Temp@9999"}, timeout=15)
    assert r3.status_code == 200
    # restore
    tok2 = requests.post(f"{API}/password-reset/request",
                         json={"email": USER["email"]}, timeout=15).json()["token"]
    requests.post(f"{API}/password-reset/confirm",
                  json={"token": tok2, "new_password": USER["password"]}, timeout=15)
    r4 = requests.post(f"{API}/login", json=USER, timeout=15)
    assert r4.status_code == 200, "FAILED TO RESTORE USER PASSWORD"
