from datetime import UTC, datetime

try:
    from backend.risk_engine import calculate_risk
except ModuleNotFoundError:
    from risk_engine import calculate_risk


async def seed_demo_data(db):
    now = datetime.now(UTC).isoformat()
    shelters = [
        {"id": "SH-PUNE-01", "name": "Shivajinagar Municipal Relief Centre", "address": "Congress House Road, Shivajinagar, Pune", "latitude": 18.5308, "longitude": 73.8475, "capacity": 320, "available_spaces": 188, "verified": True, "contact": "Use local authority directory", "data_origin": "sample", "updated_at": now},
        {"id": "SH-PUNE-02", "name": "Aundh Community Safe Haven", "address": "ITI Road, Aundh, Pune", "latitude": 18.5597, "longitude": 73.8073, "capacity": 220, "available_spaces": 94, "verified": True, "contact": "Use local authority directory", "data_origin": "sample", "updated_at": now},
        {"id": "SH-MUM-01", "name": "BKC Emergency Transit Shelter", "address": "Bandra Kurla Complex, Mumbai", "latitude": 19.0669, "longitude": 72.8696, "capacity": 500, "available_spaces": 271, "verified": True, "contact": "Use local authority directory", "data_origin": "sample", "updated_at": now},
    ]
    rescue_teams = [
        {"id": "TEAM-01", "name": "Rapid Water Rescue Unit 01", "base": "Pune Central", "status": "available", "latitude": 18.5204, "longitude": 73.8567, "members": 8, "skills": ["flood rescue", "first aid"], "data_origin": "sample"},
        {"id": "TEAM-02", "name": "Slope Response Unit 02", "base": "Mulshi", "status": "deployed", "latitude": 18.5018, "longitude": 73.5137, "members": 6, "skills": ["landslide rescue", "rope access"], "data_origin": "sample"},
    ]
    resources = [
        {"id": "RES-RAFT", "name": "Inflatable rescue rafts", "quantity": 12, "available": 8, "unit": "rafts", "team_id": "TEAM-01", "data_origin": "sample"},
        {"id": "RES-MED", "name": "Trauma medical kits", "quantity": 28, "available": 21, "unit": "kits", "team_id": "TEAM-01", "data_origin": "sample"},
        {"id": "RES-GEN", "name": "Portable generators", "quantity": 7, "available": 4, "unit": "units", "team_id": "TEAM-02", "data_origin": "sample"},
    ]
    weather = [
        {"id": "WX-PUNE-01", "location": "Shivajinagar, Pune", "latitude": 18.5308, "longitude": 73.8475, "rainfall_mm": 82.0, "temperature_c": 24, "humidity": 91, "condition": "heavy_rain", "observed_at": now, "data_origin": "sample", "source_label": "DEMO WEATHER RECORD — not live"},
        {"id": "WX-MUM-01", "location": "Mithi River Basin, Mumbai", "latitude": 19.0701, "longitude": 72.8691, "rainfall_mm": 128.0, "temperature_c": 27, "humidity": 94, "condition": "thunderstorm", "observed_at": now, "data_origin": "sample", "source_label": "DEMO WEATHER RECORD — not live"},
        {"id": "WX-MULSHI-01", "location": "Mulshi Ghat, Pune", "latitude": 18.5018, "longitude": 73.5137, "rainfall_mm": 102.0, "temperature_c": 21, "humidity": 96, "condition": "heavy_rain", "observed_at": now, "data_origin": "sample", "source_label": "DEMO WEATHER RECORD — not live"},
    ]
    risks = []
    configs = [
        ("RISK-PUNE-01", weather[0], 0.35, 0.70, 4),
        ("RISK-MUM-01", weather[1], 0.50, 0.92, 9),
        ("RISK-MULSHI-01", weather[2], 0.90, 0.78, 7),
    ]
    for risk_id, record, terrain, drainage, history in configs:
        result = calculate_risk(record["rainfall_mm"], record["condition"], terrain, drainage, history).as_dict()
        risks.append({"id": risk_id, "location": record["location"], "latitude": record["latitude"], "longitude": record["longitude"], **result, "assessed_at": now, "data_origin": "sample", "weather_id": record["id"]})
    incidents = [
        {"id": "DS-DEMO-2401", "disaster_type": "Flood", "description": "Waterlogging affecting the lower approach road; access restricted.", "location_name": "Mithi River Basin, Mumbai", "latitude": 19.0701, "longitude": 72.8691, "severity": "Critical", "status": "verified", "verified": True, "reporter_id": "sample", "assigned_team_id": "TEAM-01", "created_at": now, "updated_at": now, "data_origin": "sample", "photo_id": None},
        {"id": "DS-DEMO-2402", "disaster_type": "Landslide", "description": "Minor slope movement and debris reported beside a ghat access road.", "location_name": "Mulshi Ghat, Pune", "latitude": 18.5018, "longitude": 73.5137, "severity": "High", "status": "in_progress", "verified": True, "reporter_id": "sample", "assigned_team_id": "TEAM-02", "created_at": now, "updated_at": now, "data_origin": "sample", "photo_id": None},
        {"id": "DS-DEMO-2403", "disaster_type": "Extreme Rainfall", "description": "Drain overflow observed near the junction; no trapped persons reported.", "location_name": "Shivajinagar, Pune", "latitude": 18.5308, "longitude": 73.8475, "severity": "Moderate", "status": "reported", "verified": False, "reporter_id": "sample", "assigned_team_id": None, "created_at": now, "updated_at": now, "data_origin": "sample", "photo_id": None},
    ]

    collections = {
        "shelters": shelters,
        "rescue_teams": rescue_teams,
        "emergency_resources": resources,
        "weather_records": weather,
        "risk_assessments": risks,
        "incidents": incidents,
    }
    for name, documents in collections.items():
        for document in documents:
            operation = {"$set": document} if name == "risk_assessments" else {"$setOnInsert": document}
            await db[name].update_one({"id": document["id"]}, operation, upsert=True)