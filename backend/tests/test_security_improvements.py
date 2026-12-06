"""Focused verification for the five post-audit security improvements."""
# ruff: noqa: F401, F811

import base64
import io
import os
import time
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
import requests
from cryptography.hazmat.primitives.asymmetric import rsa
from PIL import Image
from pymongo import MongoClient
from test_disastershield_regression import BASE_URL, CONF, api, auth, records

from backend import clerk_auth


def valid_png() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (8, 8), "#00f0ff").save(output, format="PNG")
    return output.getvalue()


def test_filename_cannot_control_storage_extension(auth, records):
    response = api(auth, "citizen", "POST", "/incidents", data={
        "disaster_type": "Flood",
        "description": "TEST_Security malicious filename extension isolation",
        "location_name": "TEST_Security Pune",
        "latitude": 18.52,
        "longitude": 73.85,
        "severity": "Low",
    }, files={"photo": ("evidence.jpg/../../foreign.bin", valid_png(), "image/png")})
    assert response.status_code == 201, response.text
    incident = response.json()
    records["incidents"].append(incident["id"])
    records["files"].append(incident["photo_id"])
    with MongoClient(CONF["MONGO_URL"]) as client:
        record = client[CONF["DB_NAME"]].files.find_one({"id": incident["photo_id"]}, {"_id": 0})
    expected = f"ai-disastershield/uploads/{auth['citizen']['uid']}/"
    assert record["storage_path"].startswith(expected)
    assert record["storage_path"].endswith(".png")
    assert ".." not in record["storage_path"] and "foreign" not in record["storage_path"]


def test_clerk_rejects_wrong_issuer_and_authorized_party(monkeypatch):
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", CONF["CLERK_PUBLISHABLE_KEY"])
    monkeypatch.setenv("CORS_ORIGINS", CONF["CORS_ORIGINS"].strip('"'))
    clerk_auth._expected_issuer.cache_clear()
    clerk_auth._authorized_parties.cache_clear()
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    class SigningKey:
        key = public_key

    class Client:
        def get_signing_key_from_jwt(self, _token):
            return SigningKey()

    monkeypatch.setattr(clerk_auth, "_jwks_client", lambda _secret: Client())
    now = int(time.time())
    base_claims = {"sub": "TEST_user", "sid": "TEST_session", "iat": now, "exp": now + 120}

    wrong_issuer = jwt.encode({**base_claims, "iss": "https://foreign.example"}, private_key, algorithm="RS256")
    with pytest.raises(Exception) as error:
        clerk_auth.verify_session_token(wrong_issuer)
    assert getattr(error.value, "status_code", None) == 401

    wrong_party = jwt.encode({**base_claims, "iss": clerk_auth._expected_issuer(), "azp": "https://evil.example"}, private_key, algorithm="RS256")
    with pytest.raises(Exception) as error:
        clerk_auth.verify_session_token(wrong_party)
    assert getattr(error.value, "status_code", None) == 401


def test_cors_is_explicit():
    allowed = BASE_URL.rstrip("/")
    preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    trusted = requests.options(f"{BASE_URL}/api/incidents", headers={**preflight, "Origin": allowed}, timeout=30)
    assert trusted.headers.get("access-control-allow-origin") == allowed
    foreign = requests.options(f"{BASE_URL}/api/incidents", headers={**preflight, "Origin": "https://evil.example"}, timeout=30)
    assert foreign.headers.get("access-control-allow-origin") is None


def test_admin_only_evidence_deletion(auth, records):
    created = api(auth, "citizen", "POST", "/incidents", data={
        "disaster_type": "Flood", "description": "TEST_Security deletion workflow",
        "location_name": "TEST_Security Pune", "latitude": 18.52, "longitude": 73.85, "severity": "Low",
    }, files={"photo": ("valid.png", valid_png(), "image/png")})
    assert created.status_code == 201, created.text
    incident = created.json()
    records["incidents"].append(incident["id"])
    records["files"].append(incident["photo_id"])
    assert api(auth, "citizen", "DELETE", f"/files/{incident['photo_id']}").status_code == 403
    deleted = api(auth, "admin", "DELETE", f"/files/{incident['photo_id']}")
    assert deleted.status_code == 200 and deleted.json()["status"] == "deleted"
    assert api(auth, "citizen", "GET", f"/files/{incident['photo_id']}/download").status_code == 404
    with MongoClient(CONF["MONGO_URL"]) as client:
        database = client[CONF["DB_NAME"]]
        file_record = database.files.find_one({"id": incident["photo_id"]}, {"_id": 0})
        audit = database.audit_logs.find_one({"resource_id": incident["photo_id"]}, {"_id": 0})
    assert file_record["is_deleted"] is True and file_record["deletion_reason"] == "administrator_manual_deletion"
    assert file_record["storage_object_retained"] is True
    assert audit and audit["action"] == "evidence.access_revoked"


def test_retention_cron_auth_and_idempotency(records):
    run_id = f"TEST_retention_{uuid.uuid4()}"
    file_id = f"TEST_file_{uuid.uuid4()}"
    incident_id = f"TEST_incident_{uuid.uuid4()}"
    records["incidents"].append(incident_id)
    records["files"].append(file_id)
    with MongoClient(CONF["MONGO_URL"]) as client:
        database = client[CONF["DB_NAME"]]
        database.files.insert_one({"id": file_id, "owner_id": "TEST_owner", "storage_path": "TEST/no-object", "is_deleted": False, "created_at": datetime.now(UTC).isoformat()})
        database.incidents.insert_one({"id": incident_id, "status": "resolved", "resolved_at": (datetime.now(UTC) - timedelta(days=91)).isoformat(), "photo_id": file_id, "updated_at": datetime.now(UTC).isoformat()})
    envelope = {"event": "schedule.triggered", "schedule_id": "evidence-retention", "run_id": run_id, "dispatch_time": datetime.now(UTC).isoformat(), "job_id": "TEST_job", "data": None}
    assert requests.post(f"{BASE_URL}/api/cron/evidence-retention", json=envelope, headers={"Authorization": "Bearer wrong"}, timeout=30).status_code == 401
    secret = os.environ["WEBHOOK_CRON_SECRET"]
    headers = {"Authorization": f"Bearer {secret}", "X-Webhook-Id": run_id}
    accepted = requests.post(f"{BASE_URL}/api/cron/evidence-retention", json=envelope, headers=headers, timeout=30)
    assert accepted.status_code == 202 and accepted.json()["duplicate"] is False
    for _ in range(30):
        with MongoClient(CONF["MONGO_URL"]) as client:
            file_record = client[CONF["DB_NAME"]].files.find_one({"id": file_id}, {"_id": 0})
        if file_record and file_record.get("is_deleted"):
            break
        time.sleep(0.2)
    assert file_record["is_deleted"] is True and file_record["deletion_reason"] == "resolved_incident_90_day_retention"
    duplicate = requests.post(f"{BASE_URL}/api/cron/evidence-retention", json=envelope, headers=headers, timeout=30)
    assert duplicate.status_code == 202 and duplicate.json()["duplicate"] is True
    with MongoClient(CONF["MONGO_URL"]) as client:
        client[CONF["DB_NAME"]].cron_runs.delete_one({"run_id": run_id})


def test_public_health_is_minimal():
    response = requests.get(f"{BASE_URL}/api/health", timeout=30)
    assert response.status_code == 200
    assert response.json() == {"status": "operational"}