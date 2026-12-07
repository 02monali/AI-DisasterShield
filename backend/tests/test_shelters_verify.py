# Iteration 6: shelter verify endpoint RBAC, rescue-registered unverified flag, name_key unique race, auth 401s
# Run: /root/.venv/bin/python /app/backend/tests/run_shelters.py is for iteration 5; run this with:
#   /root/.venv/bin/python /app/backend/tests/run_shelters_verify.py  (self-cleaning by id, restores policy)
import concurrent.futures
import os
import uuid

import pytest
import requests

from test_shelters import BASE_URL, DEFAULT_POLICY, USERS, bapi, SK  # noqa: F401

CREATED = []


@pytest.fixture(scope="module")
def db():
    from pymongo import MongoClient
    return MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


@pytest.fixture(scope="module")
def H(db):
    if not SK:
        pytest.skip("no CLERK_SECRET_KEY")
    out = {}
    for role, uid in USERS.items():
        s = bapi("/sessions", {"user_id": uid})
        out[role] = {"Authorization": "Bearer " + bapi(f"/sessions/{s['id']}/tokens", {"expires_in_seconds": 1200})["jwt"]}
    yield out
    if CREATED:
        db.shelters.delete_many({"id": {"$in": CREATED}})
        db.shelter_history.delete_many({"shelter_id": {"$in": CREATED}})
    requests.put(f"{BASE_URL}/api/shelters/policy", json=DEFAULT_POLICY, headers=out["administrator"], timeout=30)


def put_policy(H, **kw):
    r = requests.put(f"{BASE_URL}/api/shelters/policy", json={**DEFAULT_POLICY, **kw}, headers=H["administrator"], timeout=30)
    assert r.status_code == 200, r.text


def payload(name=None):
    return {"name": name or f"TEST_Verify {uuid.uuid4().hex[:6]}", "address": "TEST address, Pune 411001", "latitude": 18.52,
            "longitude": 73.85, "capacity": 80, "occupied": 5, "contact": "TEST contact", "assigned_team_id": None}


def register(H, role, name=None):
    r = requests.post(f"{BASE_URL}/api/shelters", json=payload(name), headers=H[role], timeout=30)
    if r.status_code == 201:
        CREATED.append(r.json()["id"])
    return r


class TestAuthBasics:
    def test_me_with_backend_token(self, H):
        for role in USERS:
            r = requests.get(f"{BASE_URL}/api/me", headers=H[role], timeout=30)
            assert r.status_code == 200, (role, r.text)

    def test_missing_and_invalid_token_401(self):
        assert requests.get(f"{BASE_URL}/api/me", timeout=30).status_code == 401
        assert requests.get(f"{BASE_URL}/api/me", headers={"Authorization": "Bearer abc.def.ghi"}, timeout=30).status_code == 401


class TestVerify:
    def test_rescue_registered_unverified_then_admin_verifies(self, H):
        put_policy(H, registration="administrator_and_rescue")
        r = register(H, "rescue")
        assert r.status_code == 201, r.text
        s = r.json()
        assert s["verified"] is False and s["assigned_team_id"] == "TEAM-01" and s["registered_by_role"] == "rescue"
        sid = s["id"]
        assert requests.patch(f"{BASE_URL}/api/shelters/{sid}/verify", headers=H["rescue"], timeout=30).status_code == 403
        assert requests.patch(f"{BASE_URL}/api/shelters/{sid}/verify", headers=H["citizen"], timeout=30).status_code == 403
        assert requests.patch(f"{BASE_URL}/api/shelters/{sid}/verify", timeout=30).status_code == 401
        v = requests.patch(f"{BASE_URL}/api/shelters/{sid}/verify", headers=H["administrator"], timeout=30)
        assert v.status_code == 200, v.text
        assert v.json()["verified"] is True
        lst = requests.get(f"{BASE_URL}/api/shelters", headers=H["citizen"], timeout=30).json()
        got = next(x for x in lst["shelters"] if x["id"] == sid)
        assert got["verified"] is True

    def test_verify_unknown_404(self, H):
        r = requests.patch(f"{BASE_URL}/api/shelters/SH-NOPE0000/verify", headers=H["administrator"], timeout=30)
        assert r.status_code == 404

    def test_admin_registered_verified(self, H):
        r = register(H, "administrator")
        assert r.status_code == 201 and r.json()["verified"] is True


class TestDuplicateRace:
    def test_parallel_identical_posts(self, H, db):
        put_policy(H)
        name = f"TEST_Race {uuid.uuid4().hex[:6]}"
        with concurrent.futures.ThreadPoolExecutor(4) as ex:
            results = list(ex.map(lambda _: register(H, "administrator", name), range(4)))
        codes = sorted(r.status_code for r in results)
        assert codes.count(201) == 1, codes
        assert all(c == 409 for c in codes if c != 201), codes
        assert db.shelters.count_documents({"name_key": name.casefold()}) == 1

    def test_unique_index_exists(self, db):
        idx = db.shelters.index_information()
        assert "shelter_name_key_unique" in idx and idx["shelter_name_key_unique"].get("unique") is True
