# Iteration 5: shelter registration, capacity/occupancy RBAC, team assignment, policy, alerts, history
# Run: /root/.venv/bin/python /app/backend/tests/run_shelters.py   (cleans up test shelters/history, restores policy)
import json
import os
import urllib.request
import uuid

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
SK = os.environ.get("CLERK_SECRET_KEY", "")
USERS = {
    "citizen": "user_3N7zNPFYKWOEheCxKjqqOKGAeU1",
    "administrator": "user_3N7zNN00Me3cBLZVzXWwc2KhV48",
    "rescue": "user_3N80OQYaQ8NZV3dMXTSu7m9I2o5",
}
DEFAULT_POLICY = {"rescue_update_scope": "assigned", "registration": "administrator", "alert_mode": "full_and_near"}
CREATED = []


def bapi(path, body):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))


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
    # cleanup: created shelters + their history, policy defaults
    if CREATED:
        db.shelters.delete_many({"id": {"$in": CREATED}})
        db.shelter_history.delete_many({"shelter_id": {"$in": CREATED}})
    requests.put(f"{BASE_URL}/api/shelters/policy", json=DEFAULT_POLICY, headers=out["administrator"], timeout=30)


def put_policy(H, **kw):
    r = requests.put(f"{BASE_URL}/api/shelters/policy", json={**DEFAULT_POLICY, **kw}, headers=H["administrator"], timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


def payload(**kw):
    base = {"name": f"TEST_Shelter {uuid.uuid4().hex[:6]}", "address": "TEST address, Pune 411001", "latitude": 18.52,
            "longitude": 73.85, "capacity": 100, "occupied": 10, "contact": "TEST contact", "assigned_team_id": None}
    base.update(kw)
    return base


def register(H, role="administrator", **kw):
    r = requests.post(f"{BASE_URL}/api/shelters", json=payload(**kw), headers=H[role], timeout=30)
    if r.status_code == 201:
        CREATED.append(r.json()["id"])
    return r


def find(H, role, sid):
    data = requests.get(f"{BASE_URL}/api/shelters", headers=H[role], timeout=30).json()
    return data, next((s for s in data["shelters"] if s["id"] == sid), None)


class TestAnon:
    def test_anon_401(self):
        for path in ["/api/shelters", "/api/shelters/policy", "/api/shelters/SH-PUNE-01/history"]:
            assert requests.get(BASE_URL + path, timeout=30).status_code == 401, path
        assert requests.post(f"{BASE_URL}/api/shelters", json=payload(), timeout=30).status_code == 401


class TestList:
    def test_list_shape_per_role(self, H):
        put_policy(H)
        for role in USERS:
            r = requests.get(f"{BASE_URL}/api/shelters", headers=H[role], timeout=30)
            assert r.status_code == 200, (role, r.text)
            d = r.json()
            for k in ["shelters", "totals", "alerts", "policy", "permissions", "teams", "member_team_id"]:
                assert k in d, (role, k)
            assert d["policy"] == DEFAULT_POLICY
            for s in d["shelters"]:
                assert {"can_update_occupancy", "is_demo", "assigned_team_id"} <= set(s)
                assert "_id" not in s
            assert d["totals"]["demo"] >= 3
            if role == "citizen":
                assert d["teams"] == [] and d["member_team_id"] is None
                assert not any(s["can_update_occupancy"] for s in d["shelters"])
                assert d["permissions"] == {"can_register": False, "can_manage_capacity": False, "can_assign_team": False, "can_edit_policy": False}
            if role == "rescue":
                assert d["member_team_id"] == "TEAM-01" and len(d["teams"]) >= 1
                assert d["permissions"]["can_register"] is False and d["permissions"]["can_manage_capacity"] is False
            if role == "administrator":
                assert all(d["permissions"].values())
                assert all(s["can_update_occupancy"] for s in d["shelters"])
            # SH-PUNE-02 210/220 -> near_full
            assert any(a["shelter_id"] == "SH-PUNE-02" and a["level"] == "near_full" for a in d["alerts"])


class TestRegistration:
    def test_admin_register_and_persist(self, H):
        r = register(H, assigned_team_id="TEAM-02")
        assert r.status_code == 201, r.text
        s = r.json()
        assert s["id"].startswith("SH-") and len(s["id"]) == 11
        assert s["data_origin"] == "registered" and s["is_demo"] is False and s["verified"] is True
        assert s["assigned_team_id"] == "TEAM-02" and s["available_spaces"] == 90
        _, got = find(H, "citizen", s["id"])
        assert got and got["capacity"] == 100 and got["occupied"] == 10
        hist = requests.get(f"{BASE_URL}/api/shelters/{s['id']}/history", headers=H["citizen"], timeout=30).json()
        assert [e["change_type"] for e in hist["entries"]] == ["registered"]
        assert all("actor_id" not in e for e in hist["entries"])

    def test_citizen_and_rescue_forbidden_default(self, H):
        put_policy(H)
        assert register(H, "citizen").status_code == 403
        assert register(H, "rescue").status_code == 403

    @pytest.mark.parametrize("bad", [
        {"occupied": 101}, {"name": "  "}, {"name": "ab"}, {"address": "abc"}, {"latitude": 91}, {"longitude": -181},
        {"capacity": 0}, {"occupied": -1}, {"latitude": "x"},
    ])
    def test_validation_422(self, H, bad):
        assert register(H, **bad).status_code == 422

    def test_unknown_team_422(self, H):
        assert register(H, assigned_team_id="TEAM-NOPE").status_code == 422

    def test_duplicate_name_409(self, H):
        name = f"TEST_Dup {uuid.uuid4().hex[:6]}"
        assert register(H, name=name).status_code == 201
        assert register(H, name=name.upper()).status_code == 409
        assert register(H, name=f"  {name.lower()}  ").status_code == 409

    def test_rescue_register_when_allowed(self, H):
        put_policy(H, registration="administrator_and_rescue")
        try:
            d = requests.get(f"{BASE_URL}/api/shelters", headers=H["rescue"], timeout=30).json()
            assert d["permissions"]["can_register"] is True
            r = register(H, "rescue", assigned_team_id="TEAM-02")
            assert r.status_code == 201, r.text
            s = r.json()
            assert s["assigned_team_id"] == "TEAM-01" and s["verified"] is False and s["can_update_occupancy"] is True
            assert register(H, "citizen").status_code == 403
        finally:
            put_policy(H)


class TestCapacityOccupancy:
    def test_capacity_patch_rbac_validation(self, H):
        sid = register(H).json()["id"]
        url = f"{BASE_URL}/api/shelters/{sid}"
        assert requests.patch(url, json={"capacity": 50, "occupied": 5}, headers=H["rescue"], timeout=30).status_code == 403
        assert requests.patch(url, json={"capacity": 50, "occupied": 5}, headers=H["citizen"], timeout=30).status_code == 403
        assert requests.patch(url, json={"capacity": 50, "occupied": 51}, headers=H["administrator"], timeout=30).status_code == 422
        assert requests.patch(url, json={"capacity": 0, "occupied": 0}, headers=H["administrator"], timeout=30).status_code == 422
        assert requests.patch(f"{BASE_URL}/api/shelters/SH-NOPE", json={"capacity": 5, "occupied": 1}, headers=H["administrator"], timeout=30).status_code == 404
        r = requests.patch(url, json={"capacity": 150, "occupied": 140}, headers=H["administrator"], timeout=30)
        assert r.status_code == 200 and r.json()["available_spaces"] == 10
        _, got = find(H, "citizen", sid)
        assert got["capacity"] == 150 and got["occupied"] == 140

    def test_occupancy_assigned_scope(self, H):
        put_policy(H)
        sid = register(H, assigned_team_id="TEAM-01").json()["id"]
        other = register(H, assigned_team_id="TEAM-02").json()["id"]
        url = f"{BASE_URL}/api/shelters/{sid}/occupancy"
        _, view = find(H, "rescue", sid)
        assert view["can_update_occupancy"] is True
        r = requests.patch(url, json={"occupied": 42}, headers=H["rescue"], timeout=30)
        assert r.status_code == 200 and r.json()["occupied"] == 42 and r.json()["capacity_source"] == "rescue_update"
        assert requests.patch(url, json={"occupied": 101}, headers=H["rescue"], timeout=30).status_code == 422
        assert requests.patch(url, json={"occupied": -1}, headers=H["rescue"], timeout=30).status_code == 422
        assert requests.patch(url, json={"occupied": 5}, headers=H["citizen"], timeout=30).status_code == 403
        assert requests.patch(f"{BASE_URL}/api/shelters/{other}/occupancy", json={"occupied": 5}, headers=H["rescue"], timeout=30).status_code == 403
        assert requests.patch(f"{BASE_URL}/api/shelters/{other}/occupancy", json={"occupied": 5}, headers=H["administrator"], timeout=30).status_code == 200
        assert requests.patch(f"{BASE_URL}/api/shelters/SH-NOPE/occupancy", json={"occupied": 5}, headers=H["administrator"], timeout=30).status_code == 404
        # reassign away -> rescue 403
        a = requests.patch(f"{BASE_URL}/api/shelters/{sid}/assignment", json={"team_id": "TEAM-02"}, headers=H["administrator"], timeout=30)
        assert a.status_code == 200 and a.json()["assigned_team_id"] == "TEAM-02"
        assert requests.patch(url, json={"occupied": 43}, headers=H["rescue"], timeout=30).status_code == 403
        # any scope -> allowed
        put_policy(H, rescue_update_scope="any")
        try:
            assert requests.patch(url, json={"occupied": 44}, headers=H["rescue"], timeout=30).status_code == 200
        finally:
            put_policy(H)

    def test_assignment_rbac(self, H):
        sid = register(H).json()["id"]
        url = f"{BASE_URL}/api/shelters/{sid}/assignment"
        assert requests.patch(url, json={"team_id": "TEAM-01"}, headers=H["rescue"], timeout=30).status_code == 403
        assert requests.patch(url, json={"team_id": "TEAM-01"}, headers=H["citizen"], timeout=30).status_code == 403
        assert requests.patch(url, json={"team_id": "TEAM-XX"}, headers=H["administrator"], timeout=30).status_code == 422
        r = requests.patch(url, json={"team_id": None}, headers=H["administrator"], timeout=30)
        assert r.status_code == 200 and r.json()["assigned_team_id"] is None


class TestPolicyAlerts:
    def test_policy_rbac(self, H):
        assert requests.get(f"{BASE_URL}/api/shelters/policy", headers=H["citizen"], timeout=30).json() == DEFAULT_POLICY
        for role in ("citizen", "rescue"):
            assert requests.put(f"{BASE_URL}/api/shelters/policy", json=DEFAULT_POLICY, headers=H[role], timeout=30).status_code == 403
        assert requests.put(f"{BASE_URL}/api/shelters/policy", json={**DEFAULT_POLICY, "alert_mode": "bogus"}, headers=H["administrator"], timeout=30).status_code == 422
        assert requests.put(f"{BASE_URL}/api/shelters/policy", json={"alert_mode": "full_only"}, headers=H["administrator"], timeout=30).status_code == 422

    def test_alert_levels(self, H):
        full = register(H, capacity=50, occupied=50).json()["id"]
        near = register(H, capacity=100, occupied=90).json()["id"]
        below = register(H, capacity=100, occupied=89).json()["id"]
        d, _ = find(H, "citizen", full)
        levels = {a["shelter_id"]: a["level"] for a in d["alerts"]}
        assert levels.get(full) == "full" and levels.get(near) == "near_full" and below not in levels
        assert d["alerts"][0]["level"] == "full"
        put_policy(H, alert_mode="full_only")
        try:
            d, _ = find(H, "rescue", full)
            assert all(a["level"] == "full" for a in d["alerts"]) and any(a["shelter_id"] == full for a in d["alerts"])
        finally:
            put_policy(H)


class TestHistory:
    def test_baseline_then_update(self, H, db):
        sid = f"SH-T{uuid.uuid4().hex[:6].upper()}"
        CREATED.append(sid)
        db.shelters.insert_one({"id": sid, "name": f"TEST_Legacy {sid}", "address": "TEST legacy addr", "latitude": 18.5, "longitude": 73.8,
                                "capacity": 80, "available_spaces": 30, "data_origin": "registered", "updated_at": "2026-01-01T00:00:00+00:00"})
        r = requests.get(f"{BASE_URL}/api/shelters/{sid}/history", headers=H["citizen"], timeout=30).json()
        assert [e["change_type"] for e in r["entries"]] == ["current"] and r["entries"][0]["occupied"] == 50
        assert requests.patch(f"{BASE_URL}/api/shelters/{sid}/occupancy", json={"occupied": 60}, headers=H["administrator"], timeout=30).status_code == 200
        assert requests.patch(f"{BASE_URL}/api/shelters/{sid}", json={"capacity": 90, "occupied": 70}, headers=H["administrator"], timeout=30).status_code == 200
        e = requests.get(f"{BASE_URL}/api/shelters/{sid}/history", headers=H["rescue"], timeout=30).json()["entries"]
        assert [x["change_type"] for x in e] == ["baseline", "occupancy_update", "capacity_update"]
        assert [x["occupied"] for x in e] == [50, 60, 70] and e[-1]["capacity"] == 90
        assert [x["recorded_at"] for x in e] == sorted(x["recorded_at"] for x in e)
        assert all("actor_id" not in x and "_id" not in x for x in e)

    def test_history_404(self, H):
        assert requests.get(f"{BASE_URL}/api/shelters/SH-NOPE/history", headers=H["citizen"], timeout=30).status_code == 404
