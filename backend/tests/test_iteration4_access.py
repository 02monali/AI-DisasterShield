# Iteration 4: role access (citizen/admin/rescue), startup readiness, evidence upload (lazy storage init)
# Run: /root/.venv/bin/python /app/backend/tests/run_iteration4.py
import json
import os
import struct
import time
import urllib.request
import zlib

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
SK = os.environ.get("CLERK_SECRET_KEY", "")
KNOWN = {
    "citizen": {"id": "user_3N7zNPFYKWOEheCxKjqqOKGAeU1", "email": "test_citizen_59fe6e+clerk_test@example.com"},
    "administrator": {"id": "user_3N7zNN00Me3cBLZVzXWwc2KhV48", "email": "test_administrator_1e28b5+clerk_test@example.com"},
}
RESCUE_EMAIL = "test_rescue_it4+clerk_test@example.com"


def bapi(path, body=None, method="POST"):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method, headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))


def token_for(uid):
    s = bapi("/sessions", {"user_id": uid})
    return bapi(f"/sessions/{s['id']}/tokens", {"expires_in_seconds": 900})["jwt"]


def png_bytes():
    raw = b"\x00\xff\x00\x00"
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


@pytest.fixture(scope="module")
def db():
    from pymongo import MongoClient
    return MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


@pytest.fixture(scope="module")
def users(db):
    if not SK:
        pytest.skip("CLERK_SECRET_KEY not in env")
    users = {k: dict(v) for k, v in KNOWN.items()}
    found = bapi(f"/users?email_address={urllib.request.quote(RESCUE_EMAIL)}", None, "GET")
    if found:
        rescue_id = found[0]["id"]
    else:
        rescue_id = bapi("/users", {"email_address": [RESCUE_EMAIL], "password": "Test-pass-12345!", "skip_password_checks": True})["id"]
    users["rescue"] = {"id": rescue_id, "email": RESCUE_EMAIL}
    for role, info in users.items():
        info["token"] = token_for(info["id"])
        r = requests.get(f"{BASE_URL}/api/me", headers={"Authorization": f"Bearer {info['token']}"}, timeout=30)
        assert r.status_code == 200, (role, r.text)
    db.users.update_one({"user_id": rescue_id}, {"$set": {"role": "rescue", "env": "preview"}})
    with open("/tmp/clerk_test_users.json", "w") as f:
        json.dump({k: {"id": v["id"], "email": v["email"]} for k, v in users.items()}, f)
    return users


def h(users, role):
    return {"Authorization": f"Bearer {users[role]['token']}"}


# --- startup readiness ---
class TestReadiness:
    def test_health_and_config_fast(self):
        t = time.time()
        assert requests.get(f"{BASE_URL}/api/health", timeout=15).json()["status"] == "operational"
        c = requests.get(f"{BASE_URL}/api/clerk/config", timeout=15).json()
        assert c["enabled"] is True and c["publishable_key"].startswith("pk_test_")
        assert time.time() - t < 6

    def test_me_no_token_401(self):
        assert requests.get(f"{BASE_URL}/api/me", timeout=15).status_code == 401


# --- role access ---
class TestRoles:
    def test_citizen_me(self, users):
        r = requests.get(f"{BASE_URL}/api/me", headers=h(users, "citizen"), timeout=15)
        assert r.json()["role"] == "citizen"

    def test_citizen_admin_403(self, users):
        assert requests.get(f"{BASE_URL}/api/dashboard/admin", headers=h(users, "citizen"), timeout=15).status_code == 403

    def test_citizen_rescue_403(self, users):
        assert requests.get(f"{BASE_URL}/api/dashboard/rescue", headers=h(users, "citizen"), timeout=15).status_code == 403

    def test_admin_dashboard_200(self, users):
        r = requests.get(f"{BASE_URL}/api/dashboard/admin", headers=h(users, "administrator"), timeout=15)
        assert r.status_code == 200 and "metrics" in r.json()

    def test_rescue_me_role(self, users):
        assert requests.get(f"{BASE_URL}/api/me", headers=h(users, "rescue"), timeout=15).json()["role"] == "rescue"

    def test_rescue_dashboard_200(self, users):
        r = requests.get(f"{BASE_URL}/api/dashboard/rescue", headers=h(users, "rescue"), timeout=15)
        assert r.status_code == 200 and "incidents" in r.json()

    def test_rescue_admin_403(self, users):
        assert requests.get(f"{BASE_URL}/api/dashboard/admin", headers=h(users, "rescue"), timeout=15).status_code == 403

    def test_rescue_citizen_dashboard_403(self, users):
        assert requests.get(f"{BASE_URL}/api/dashboard/citizen", headers=h(users, "rescue"), timeout=15).status_code == 403

    def test_weather_record_shape(self, users):
        w = requests.get(f"{BASE_URL}/api/dashboard/citizen", headers=h(users, "citizen"), timeout=15).json()["weather"]
        assert w is not None
        print("WEATHER", {k: w.get(k) for k in ("condition", "temperature_c", "rainfall_mm", "humidity", "location")})


# --- evidence upload with lazily initialised storage ---
class TestEvidence:
    def test_incident_with_png(self, users, db):
        files = {"photo": ("test.png", png_bytes(), "image/png")}
        data = {"disaster_type": "Flood", "description": "TEST_ iteration4 evidence upload check", "location_name": "TEST_ Pune",
                "latitude": "18.52", "longitude": "73.85", "severity": "Low"}
        r = requests.post(f"{BASE_URL}/api/incidents", headers=h(users, "citizen"), data=data, files=files, timeout=90)
        try:
            assert r.status_code == 201, r.text
            inc = r.json()
            assert inc["photo_id"]
            g = requests.get(f"{BASE_URL}/api/incidents/{inc['id']}", headers=h(users, "citizen"), timeout=15)
            assert g.status_code == 200 and g.json()["photo_id"] == inc["photo_id"]
            d = requests.get(f"{BASE_URL}/api/files/{inc['photo_id']}/download", headers=h(users, "citizen"), timeout=60)
            assert d.status_code == 200 and d.content[:8] == b"\x89PNG\r\n\x1a\n"
        finally:
            if r.status_code == 201:
                inc = r.json()
                db.incidents.delete_one({"id": inc["id"]})
                if inc.get("photo_id"):
                    db.files.delete_one({"id": inc["photo_id"]})
