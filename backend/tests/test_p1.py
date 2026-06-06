"""P1 additions: customer details, CSV import, password reset."""
import os, io, time, requests, pytest

BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE}/api"
ADMIN = {"email": "admin@buylytics.com", "password": "Admin@123"}
USER = {"email": "user@buylytics.com", "password": "User@123"}

@pytest.fixture(scope="module")
def admin_tok():
    r = requests.post(f"{API}/login", json=ADMIN, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]

def H(t): return {"Authorization": f"Bearer {t}"}

# Customer details
def test_customer_details_ok(admin_tok):
    r = requests.get(f"{API}/customers/1/details", headers=H(admin_tok), timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("customer","stats","monthly","categories","timeline"):
        assert k in d
    assert d["customer"]["id"] == 1

def test_customer_details_404(admin_tok):
    r = requests.get(f"{API}/customers/999999/details", headers=H(admin_tok), timeout=15)
    assert r.status_code == 404

# CSV import
def test_csv_import_creates_and_dedupes(admin_tok):
    ts = int(time.time())
    csv1 = f"name,email,phone,age,gender,city,country,segment\nTEST_A,test_a_{ts}@ex.com,111,30,M,NY,US,New\nTEST_B,test_b_{ts}@ex.com,222,40,F,LA,US,New\n"
    files = {"file": (f"u_{ts}.csv", csv1, "text/csv")}
    r = requests.post(f"{API}/customers/import-csv", headers=H(admin_tok), files=files, timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["created"] == 2 and d["skipped_duplicates"] == 0

    # Re-upload same → duplicates
    files2 = {"file": (f"u2_{ts}.csv", csv1, "text/csv")}
    r2 = requests.post(f"{API}/customers/import-csv", headers=H(admin_tok), files=files2, timeout=20)
    assert r2.status_code == 200
    assert r2.json()["skipped_duplicates"] == 2

def test_csv_import_missing_file(admin_tok):
    r = requests.post(f"{API}/customers/import-csv", headers=H(admin_tok), timeout=10)
    assert r.status_code == 400

# Password reset
def test_password_reset_full_flow_and_restore():
    # request token for existing user
    r = requests.post(f"{API}/password-reset/request", json={"email": USER["email"]}, timeout=15)
    assert r.status_code == 200
    tok = r.json().get("token")
    assert tok

    # confirm with new password
    newp = "Temp@9999"
    r2 = requests.post(f"{API}/password-reset/confirm", json={"token": tok, "new_password": newp}, timeout=15)
    assert r2.status_code == 200, r2.text

    # login with new password
    r3 = requests.post(f"{API}/login", json={"email": USER["email"], "password": newp}, timeout=15)
    assert r3.status_code == 200

    # reused token → 400
    r4 = requests.post(f"{API}/password-reset/confirm", json={"token": tok, "new_password": "X@1234"}, timeout=15)
    assert r4.status_code == 400

    # RESTORE original password via new token
    r5 = requests.post(f"{API}/password-reset/request", json={"email": USER["email"]}, timeout=15)
    tok2 = r5.json()["token"]
    r6 = requests.post(f"{API}/password-reset/confirm", json={"token": tok2, "new_password": USER["password"]}, timeout=15)
    assert r6.status_code == 200
    # verify restored
    r7 = requests.post(f"{API}/login", json=USER, timeout=15)
    assert r7.status_code == 200

def test_password_reset_nonexistent_no_leak():
    r = requests.post(f"{API}/password-reset/request", json={"email": "nope_xyz@nowhere.com"}, timeout=15)
    assert r.status_code == 200
    assert r.json().get("token") is None

def test_password_reset_bad_token():
    r = requests.post(f"{API}/password-reset/confirm", json={"token": "garbage_xyz", "new_password": "Test@123"}, timeout=15)
    assert r.status_code == 400
