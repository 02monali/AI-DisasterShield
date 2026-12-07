# Regression: preview boot (env/CORS hardening), Clerk config, signed-in roles (iteration 3)
# Run with backend process env, e.g.:
#   env $(tr '\0' '\n' < /proc/$(pgrep -f "uvicorn server:app" | head -1)/environ | grep -E '^(CLERK_SECRET_KEY|MONGO_URL|DB_NAME)=' | xargs) \
#   REACT_APP_BACKEND_URL=... pytest backend/tests/test_preview_boot_clerk.py
import importlib
import json
import os
import subprocess
import sys
import urllib.request
import uuid

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
SK = os.environ.get("CLERK_SECRET_KEY", "")
BACKEND_DIR = "/app/backend"


def bapi(path, body=None, method="POST"):
    req = urllib.request.Request(
        "https://api.clerk.com/v1" + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"},
    )
    return json.load(urllib.request.urlopen(req))


# --- Public endpoints ---
class TestPublic:
    def test_clerk_config(self):
        r = requests.get(f"{BASE_URL}/api/clerk/config", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["enabled"] is True
        assert d["publishable_key"].startswith("pk_test_")

    def test_health(self):
        r = requests.get(f"{BASE_URL}/api/health", timeout=15)
        assert r.status_code == 200 and r.json()["status"] == "operational"

    def test_public_overview(self):
        r = requests.get(f"{BASE_URL}/api/public/overview", timeout=15)
        assert r.status_code == 200
        assert isinstance(r.json().get("risks"), list) and r.json()["risks"]

    def test_cors_preview_origin(self):
        r = requests.get(f"{BASE_URL}/api/health", headers={"Origin": BASE_URL}, timeout=15)
        assert r.headers.get("access-control-allow-origin") == BASE_URL

    def test_cors_foreign_origin_refused(self):
        r = requests.get(f"{BASE_URL}/api/health", headers={"Origin": "https://evil.example"}, timeout=15)
        assert r.headers.get("access-control-allow-origin") is None


# --- trusted_origins() hardening (subprocess with env overrides) ---
def _origins(env_overrides):
    env = {k: v for k, v in os.environ.items() if k not in ("CORS_ORIGINS", "APP_URL")}
    env.update(env_overrides)
    code = "import clerk_auth, json; print(json.dumps(clerk_auth.trusted_origins()))"
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


class TestTrustedOrigins:
    def test_wildcard_ignored(self):
        assert _origins({"CORS_ORIGINS": "*"}) == []

    def test_missing(self):
        assert _origins({}) == []

    def test_app_url_trusted(self):
        assert _origins({"CORS_ORIGINS": "*", "APP_URL": "https://a.example/"}) == ["https://a.example"]

    def test_mixed_dedup(self):
        assert _origins({"CORS_ORIGINS": ' "https://a.example" ,*, https://b.example,bad', "APP_URL": "https://a.example"}) == ["https://a.example", "https://b.example"]

    def test_server_imports_with_wildcard(self):
        env = {k: v for k, v in os.environ.items() if k not in ("CORS_ORIGINS", "APP_URL")}
        env["CORS_ORIGINS"] = "*"
        out = subprocess.run([sys.executable, "-c", "import server; print('OK')"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=90)
        assert "OK" in out.stdout, out.stderr[-1500:]


# --- Signed-in flows ---
@pytest.fixture(scope="module")
def users():
    if not SK:
        pytest.skip("CLERK_SECRET_KEY not in env")
    from pymongo import MongoClient
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    created = {}
    for role in ("citizen", "administrator"):
        email = f"test_{role}_{uuid.uuid4().hex[:6]}+clerk_test@example.com"
        u = bapi("/users", {"email_address": [email], "password": "Test-pass-12345!", "skip_password_checks": True})
        s = bapi("/sessions", {"user_id": u["id"]})
        tok = bapi(f"/sessions/{s['id']}/tokens", {"expires_in_seconds": 600})["jwt"]
        created[role] = {"id": u["id"], "email": email, "token": tok}
    # provision both via /api/me, then promote admin
    for role, info in created.items():
        r = requests.get(f"{BASE_URL}/api/me", headers={"Authorization": f"Bearer {info['token']}"}, timeout=30)
        assert r.status_code == 200, r.text
    db.users.update_one({"user_id": created["administrator"]["id"]}, {"$set": {"role": "administrator", "env": "preview"}})
    yield created


class TestSignedIn:
    def test_me_requires_token(self):
        assert requests.get(f"{BASE_URL}/api/me", timeout=15).status_code == 401

    def test_me_bad_token(self):
        assert requests.get(f"{BASE_URL}/api/me", headers={"Authorization": "Bearer abc.def.ghi"}, timeout=15).status_code == 401

    def test_me_citizen(self, users):
        r = requests.get(f"{BASE_URL}/api/me", headers={"Authorization": f"Bearer {users['citizen']['token']}"}, timeout=15)
        assert r.status_code == 200
        body = json.dumps(r.json())
        assert "citizen" in body

    def test_citizen_dashboard(self, users):
        r = requests.get(f"{BASE_URL}/api/dashboard/citizen", headers={"Authorization": f"Bearer {users['citizen']['token']}"}, timeout=15)
        assert r.status_code == 200

    def test_citizen_admin_forbidden(self, users):
        r = requests.get(f"{BASE_URL}/api/dashboard/admin", headers={"Authorization": f"Bearer {users['citizen']['token']}"}, timeout=15)
        assert r.status_code == 403

    def test_admin_dashboard(self, users):
        r = requests.get(f"{BASE_URL}/api/dashboard/admin", headers={"Authorization": f"Bearer {users['administrator']['token']}"}, timeout=15)
        assert r.status_code == 200

    def test_admin_me_role(self, users):
        r = requests.get(f"{BASE_URL}/api/me", headers={"Authorization": f"Bearer {users['administrator']['token']}"}, timeout=15)
        assert "administrator" in json.dumps(r.json())

    def test_dump_users(self, users):
        with open("/tmp/clerk_test_users.json", "w") as f:
            json.dump({k: {"id": v["id"], "email": v["email"]} for k, v in users.items()}, f)
