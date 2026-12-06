from datetime import UTC, datetime, timedelta

from backend import server


def create_incident(env, *, description="Isolated persistent incident report", user="isolated-citizen", with_photo=True):
    files = {"photo": ("evidence.png", env["png"](), "image/png")} if with_photo else None
    response = env["client"].post(
        "/api/incidents",
        headers=env["headers"]("citizen", user),
        data={
            "disaster_type": "Flood",
            "description": description,
            "location_name": "Isolated Test Sector",
            "latitude": "18.5204",
            "longitude": "73.8567",
            "severity": "High",
        },
        files=files,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_operations_dashboard_and_map_are_role_protected(isolated_app):
    env = isolated_app
    admin = env["client"].get("/api/dashboard/admin", headers=env["headers"]("administrator"))
    assert admin.status_code == 200
    assert admin.json()["metrics"]["total_incidents"] >= 3
    assert admin.json()["rescue_teams"]
    assert env["client"].get("/api/dashboard/admin", headers=env["headers"]("citizen")).status_code == 403
    map_response = env["client"].get("/api/map-data", headers=env["headers"]("citizen"))
    assert map_response.status_code == 200 and map_response.json()["shelters"]


def test_incident_triage_persistence_and_state_transitions(isolated_app):
    env = isolated_app
    incident = create_incident(env)
    persisted = env["run"](env["db"].incidents.find_one({"id": incident["id"]}, {"_id": 0}))
    assert persisted["status"] == "reported" and persisted["reporter_id"] == "isolated-citizen"

    assigned = env["client"].patch(f"/api/incidents/{incident['id']}/assign", headers=env["headers"]("administrator"), json={"team_id": "TEAM-01"})
    assert assigned.status_code == 200 and assigned.json()["status"] == "dispatching"
    resolved = env["client"].patch(f"/api/incidents/{incident['id']}/status", headers=env["headers"]("rescue"), json={"status": "resolved"})
    assert resolved.status_code == 200 and resolved.json().get("resolved_at")
    reverse = env["client"].patch(f"/api/incidents/{incident['id']}/status", headers=env["headers"]("rescue"), json={"status": "in_progress"})
    assert reverse.status_code == 409
    unassigned = env["client"].patch(f"/api/incidents/{incident['id']}/assign", headers=env["headers"]("administrator"), json={"team_id": None})
    assert unassigned.status_code == 200 and unassigned.json()["status"] == "verified"
    assert "resolved_at" not in unassigned.json()


def test_risk_simulator_and_access_control(isolated_app):
    env = isolated_app
    payload = {"location": "Isolated Sector", "latitude": 18.52, "longitude": 73.85, "rainfall_mm": 112, "weather_condition": "heavy_rain", "terrain_risk": 0.7, "drainage_saturation": 0.8, "historical_incidents": 6}
    denied = env["client"].post("/api/risk/assessments", headers=env["headers"]("citizen"), json=payload)
    assert denied.status_code == 403
    created = env["client"].post("/api/risk/assessments", headers=env["headers"]("administrator"), json=payload)
    assert created.status_code == 201
    assert created.json()["score"] == sum(item["contribution"] for item in created.json()["factors"])
    stored = env["run"](env["db"].risk_assessments.find_one({"id": created.json()["id"]}, {"_id": 0}))
    assert stored and stored["location"] == "Isolated Sector"

    assert env["client"].get("/api/users", headers=env["headers"]("citizen")).status_code == 403
    users = env["client"].get("/api/users", headers=env["headers"]("administrator"))
    assert users.status_code == 200 and len(users.json()["users"]) == 3
    changed = env["client"].patch("/api/users/isolated-citizen/role", headers=env["headers"]("administrator"), json={"role": "rescue"})
    assert changed.status_code == 200 and changed.json()["team_id"] == "TEAM-01"
    stored_user = env["run"](env["db"].users.find_one({"user_id": "isolated-citizen"}, {"_id": 0}))
    assert stored_user["role"] == "rescue"
    last_admin = env["client"].patch("/api/users/isolated-admin/role", headers=env["headers"]("administrator"), json={"role": "citizen"})
    assert last_admin.status_code == 409


def test_evidence_management_isolated_from_external_storage(isolated_app):
    env = isolated_app
    incident = create_incident(env, description="Isolated evidence management report")
    file_record = env["run"](env["db"].files.find_one({"id": incident["photo_id"]}, {"_id": 0}))
    assert file_record["storage_path"] in env["objects"]
    assert env["client"].get(f"/api/files/{incident['photo_id']}/download", headers=env["headers"]("citizen")).status_code == 200
    assert env["client"].get(f"/api/files/{incident['photo_id']}/download", headers=env["headers"]("citizen", "isolated-other")).status_code == 404
    assert env["client"].delete(f"/api/files/{incident['photo_id']}", headers=env["headers"]("citizen")).status_code == 403
    deleted = env["client"].delete(f"/api/files/{incident['photo_id']}", headers=env["headers"]("administrator"))
    assert deleted.status_code == 200 and deleted.json()["status"] == "deleted"
    assert env["client"].get(f"/api/files/{incident['photo_id']}/download", headers=env["headers"]("administrator")).status_code == 404
    audit = env["run"](env["db"].audit_logs.find_one({"resource_id": incident["photo_id"]}, {"_id": 0}))
    assert audit and audit["action"] == "evidence.access_revoked"


def test_evidence_provider_failure_returns_safe_503(isolated_app, monkeypatch):
    env = isolated_app
    incident = create_incident(env, description="Isolated storage failure report")
    monkeypatch.setattr(server, "get_object", lambda _path: (_ for _ in ()).throw(RuntimeError("isolated provider failure")))
    response = env["client"].get(f"/api/files/{incident['photo_id']}/download", headers=env["headers"]("citizen"))
    assert response.status_code == 503
    assert response.json()["detail"] == "Evidence storage is temporarily unavailable"


def test_retention_and_missing_metadata_are_terminal(isolated_app):
    env = isolated_app
    incident = create_incident(env, description="Isolated retention policy report")
    old = (datetime.now(UTC) - timedelta(days=91)).isoformat()
    env["run"](env["db"].incidents.update_one({"id": incident["id"]}, {"$set": {"status": "resolved", "resolved_at": old}}))
    env["run"](env["db"].cron_runs.insert_one({"run_id": "isolated-retention", "status": "queued", "created_at": server.utc_now()}))
    env["run"](server.process_evidence_retention("isolated-retention"))
    retained = env["run"](env["db"].files.find_one({"id": incident["photo_id"]}, {"_id": 0}))
    assert retained["is_deleted"] is True
    run = env["run"](env["db"].cron_runs.find_one({"run_id": "isolated-retention"}, {"_id": 0}))
    assert run["status"] == "completed" and run["deleted_count"] == 1