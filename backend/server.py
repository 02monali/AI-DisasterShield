# ruff: noqa: B008, BLE001, I001
import asyncio
import io
import json
import logging
import os
import hmac
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

from emergentintegrations.llm.chat import LlmChat, StreamDone, TextDelta, UserMessage
from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from motor.motor_asyncio import AsyncIOMotorClient
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field, field_validator, model_validator
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.errors import DuplicateKeyError
from starlette.middleware.cors import CORSMiddleware

try:
    from backend.authz import IN_ENV, ROLES, RANK, configure_authz, effective_role
    from backend.clerk_auth import clerk_router, trusted_origins
    from backend.risk_engine import calculate_risk
    from backend.seed_data import seed_demo_data
    from backend.storage_service import get_object, init_storage, put_object
except ModuleNotFoundError:
    from authz import IN_ENV, ROLES, RANK, configure_authz, effective_role
    from clerk_auth import clerk_router, trusted_origins
    from risk_engine import calculate_risk
    from seed_data import seed_demo_data
    from storage_service import get_object, init_storage, put_object

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = client[os.environ["DB_NAME"]]


async def _init_storage_in_background():
    try:
        await asyncio.to_thread(init_storage)
        logger.info("Managed storage initialized")
    except Exception as exc:
        logger.warning("Managed storage will retry on first upload: %s", exc)


@asynccontextmanager
async def lifespan(application: FastAPI):
    index_task = None
    storage_task = None
    try:
        index_task = asyncio.create_task(ensure_indexes())
        application.state.index_task = index_task
        await seed_demo_data(db)
        # Storage setup is a network call; never let it delay API (and sign-in config) availability.
        storage_task = asyncio.create_task(_init_storage_in_background())
        yield
    finally:
        for task in (index_task, storage_task):
            if task is not None and not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        client.close()


app = FastAPI(title="AI DisasterShield API", version="1.0.0", lifespan=lifespan)
api_router = APIRouter(prefix="/api")
current_member, require_role, require_permission = configure_authz(db)

INDEXES = {
    "users": [IndexModel([("user_id", ASCENDING)], unique=True, name="user_id_unique"), IndexModel([("env", ASCENDING), ("role", ASCENDING)], name="env_role")],
    "incidents": [IndexModel([("id", ASCENDING)], unique=True, name="incident_id_unique"), IndexModel([("reporter_id", ASCENDING), ("created_at", DESCENDING)], name="reporter_created"), IndexModel([("status", ASCENDING), ("severity", ASCENDING)], name="status_severity")],
    "risk_assessments": [IndexModel([("id", ASCENDING)], unique=True, name="risk_id_unique"), IndexModel([("assessed_at", DESCENDING)], name="assessed_desc")],
    "weather_records": [IndexModel([("id", ASCENDING)], unique=True, name="weather_id_unique")],
    "shelters": [IndexModel([("id", ASCENDING)], unique=True, name="shelter_id_unique")],
    "rescue_teams": [IndexModel([("id", ASCENDING)], unique=True, name="team_id_unique")],
    "emergency_resources": [IndexModel([("id", ASCENDING)], unique=True, name="resource_id_unique")],
    "files": [IndexModel([("id", ASCENDING)], unique=True, name="file_id_unique"), IndexModel([("owner_id", ASCENDING)], name="file_owner")],
    "chat_messages": [IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="chat_user_created")],
    "rate_limits": [IndexModel([("id", ASCENDING)], unique=True, name="rate_limit_id_unique"), IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0, name="rate_limit_expiry")],
    "audit_logs": [IndexModel([("created_at", DESCENDING)], name="audit_created"), IndexModel([("resource_id", ASCENDING), ("created_at", DESCENDING)], name="audit_resource")],
    "cron_runs": [IndexModel([("run_id", ASCENDING)], unique=True, name="cron_run_unique"), IndexModel([("created_at", DESCENDING)], name="cron_created")],
}

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
EVIDENCE_RETENTION_DAYS = 90
INCIDENT_MAP_PROJECTION = {
    "_id": 0,
    "id": 1,
    "disaster_type": 1,
    "location_name": 1,
    "latitude": 1,
    "longitude": 1,
    "severity": 1,
    "status": 1,
    "verified": 1,
    "data_origin": 1,
}


class RiskInput(BaseModel):
    location: str = Field(min_length=2, max_length=120)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    rainfall_mm: float = Field(ge=0, le=1000)
    weather_condition: str = Field(pattern="^(clear|cloudy|rain|heavy_rain|thunderstorm)$")
    terrain_risk: float = Field(ge=0, le=1)
    drainage_saturation: float = Field(ge=0, le=1)
    historical_incidents: int = Field(ge=0, le=1000)

    @field_validator("location")
    @classmethod
    def validate_location(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Location must contain meaningful text")
        return value


class IncidentStatusIn(BaseModel):
    status: str = Field(pattern="^(reported|verified|dispatching|in_progress|resolved)$")


class AssignmentIn(BaseModel):
    team_id: str | None = None


class RoleIn(BaseModel):
    role: str


class ShelterCapacityIn(BaseModel):
    capacity: int = Field(ge=1, le=100000)
    occupied: int = Field(ge=0, le=100000)

    @model_validator(mode="after")
    def occupied_within_capacity(self):
        if self.occupied > self.capacity:
            raise ValueError("Occupied spaces cannot exceed total capacity")
        return self


def shelter_view(doc: dict) -> dict:
    """Normalise a shelter record: capacity, occupied and available always agree."""
    capacity = max(int(doc.get("capacity") or 0), 0)
    if doc.get("occupied") is not None:
        occupied = int(doc["occupied"])
    else:
        occupied = capacity - int(doc.get("available_spaces") or 0)
    occupied = min(max(occupied, 0), capacity)
    available = capacity - occupied
    ratio = available / capacity if capacity else 0
    status = "full" if available == 0 else "limited" if ratio < 0.2 else "available"
    return {
        **doc,
        "capacity": capacity,
        "occupied": occupied,
        "available_spaces": available,
        "occupancy_percent": round(occupied * 100 / capacity) if capacity else 100,
        "availability_status": status,
    }


async def list_shelters(limit: int = 100) -> list[dict]:
    docs = await db.shelters.find({}, {"_id": 0}).sort("name", 1).limit(limit).to_list(limit)
    return [shelter_view(doc) for doc in docs]


class ChatIn(BaseModel):
    message: str = Field(min_length=2, max_length=1000)
    language: str = Field(pattern="^(en|hi|mr)$")
    conversation_id: str = Field(default_factory=lambda: str(uuid.uuid4()), max_length=80)


class CronEnvelope(BaseModel):
    event: str = Field(pattern="^schedule\\.triggered$")
    schedule_id: str = Field(min_length=1, max_length=80)
    run_id: str = Field(min_length=1, max_length=160)
    dispatch_time: str
    job_id: str | None = None
    data: None = None


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def verified_image_type(data: bytes) -> str | None:
    format_to_mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.width < 1 or image.height < 1 or image.width * image.height > MAX_IMAGE_PIXELS:
                return None
            image_format = image.format
            image.verify()
        with Image.open(io.BytesIO(data)) as decoded:
            if decoded.format != image_format or decoded.width * decoded.height > MAX_IMAGE_PIXELS:
                return None
            decoded.load()
        return format_to_mime.get(image_format)
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


async def enforce_rate_limit(user_id: str, action: str, limit: int, window_seconds: int) -> None:
    now = datetime.now(UTC)
    bucket = int(now.timestamp()) // window_seconds
    key = f"{user_id}:{action}:{bucket}"
    record = await db.rate_limits.find_one_and_update(
        {"id": key},
        {
            "$inc": {"count": 1},
            "$setOnInsert": {
                "id": key,
                "user_id": user_id,
                "action": action,
                "expires_at": now + timedelta(seconds=window_seconds * 2),
            },
        },
        upsert=True,
        projection={"_id": 0},
        return_document=ReturnDocument.AFTER,
    )
    if record["count"] > limit:
        raise HTTPException(status_code=429, detail="Too many requests. Please wait before trying again.", headers={"Retry-After": str(window_seconds)})


async def record_audit(action: str, resource_id: str, actor_id: str, details: dict | None = None, resource_type: str = "evidence") -> None:
    await db.audit_logs.insert_one({
        "id": str(uuid.uuid4()),
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "actor_id": actor_id,
        "details": details or {},
        "created_at": utc_now(),
    })


async def soft_delete_evidence(file_id: str, actor_id: str, reason: str) -> dict:
    now = utc_now()
    record = await db.files.find_one({"id": file_id}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="Evidence not found")
    if record.get("is_deleted"):
        return {"file_id": file_id, "status": "already_deleted", "deleted_at": record.get("deleted_at")}
    incident = await db.incidents.find_one({"photo_id": file_id}, {"_id": 0, "id": 1})
    result = await db.files.update_one(
        {"id": file_id, "is_deleted": False},
        {"$set": {
            "is_deleted": True,
            "deleted_at": now,
            "deleted_by": actor_id,
            "deletion_reason": reason,
            "storage_object_retained": True,
        }},
    )
    if not result.matched_count:
        current = await db.files.find_one({"id": file_id}, {"_id": 0, "deleted_at": 1})
        return {"file_id": file_id, "status": "already_deleted", "deleted_at": current.get("deleted_at") if current else None}
    if incident:
        await db.incidents.update_one(
            {"id": incident["id"]},
            {"$set": {"evidence_deleted_at": now, "evidence_deletion_reason": reason, "updated_at": now}},
        )
    await record_audit("evidence.access_revoked", file_id, actor_id, {"reason": reason, "incident_id": incident.get("id") if incident else None})
    return {"file_id": file_id, "status": "deleted", "deleted_at": now}


async def process_evidence_retention(run_id: str) -> None:
    cutoff = (datetime.now(UTC) - timedelta(days=EVIDENCE_RETENTION_DAYS)).isoformat()
    deleted = 0
    failed = 0
    try:
        last_id = ""
        while True:
            incidents = await db.incidents.find(
                {
                    "id": {"$gt": last_id},
                    "status": "resolved",
                    "resolved_at": {"$lte": cutoff},
                    "photo_id": {"$type": "string"},
                    "evidence_deleted_at": {"$exists": False},
                },
                {"_id": 0, "id": 1, "photo_id": 1},
            ).sort("id", ASCENDING).limit(250).to_list(250)
            if not incidents:
                break
            for incident in incidents:
                last_id = incident["id"]
                try:
                    result = await soft_delete_evidence(incident["photo_id"], "retention-policy", "resolved_incident_90_day_retention")
                    if result["status"] in {"deleted", "already_deleted"}:
                        deleted += 1
                except HTTPException as exc:
                    failed += 1
                    if exc.status_code == 404:
                        now = utc_now()
                        await db.incidents.update_one(
                            {"id": incident["id"], "evidence_deleted_at": {"$exists": False}},
                            {"$set": {"evidence_deleted_at": now, "evidence_deletion_reason": "retention_file_metadata_missing", "updated_at": now}},
                        )
                        await record_audit("evidence.retention_metadata_missing", incident["photo_id"], "retention-policy", {"incident_id": incident["id"]})
        await db.cron_runs.update_one(
            {"run_id": run_id},
            {"$set": {"status": "completed", "completed_at": utc_now(), "deleted_count": deleted, "failed_count": failed}},
        )
    except Exception as exc:
        logger.error("Evidence retention run failed: %s", exc)
        await db.cron_runs.update_one(
            {"run_id": run_id},
            {"$set": {"status": "failed", "completed_at": utc_now(), "failed_count": failed + 1}},
        )


async def ensure_indexes():
    for collection, models in INDEXES.items():
        for model in models:
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logger.error("Index error for %s: %s", collection, exc)


@api_router.get("/health")
async def health():
    try:
        await db.command("ping")
    except Exception:
        raise HTTPException(status_code=503, detail="Database readiness check failed")
    return {"status": "operational"}


@api_router.get("/public/overview")
async def public_overview():
    risks = await db.risk_assessments.find({"data_origin": "sample"}, {"_id": 0}).sort("score", -1).to_list(10)
    incidents = await db.incidents.find({"data_origin": "sample"}, {"_id": 0, "reporter_id": 0}).sort("created_at", -1).to_list(6)
    return {"risks": risks, "incidents": incidents, "disclaimer": "Demonstration records — not live weather or official alerts"}


@api_router.get("/me")
async def get_me(member: dict = Depends(current_member)):
    return member


@api_router.get("/dashboard/citizen")
async def citizen_dashboard(member: dict = Depends(require_role("citizen", "administrator"))):
    risk = await db.risk_assessments.find_one({"id": "RISK-PUNE-01"}, {"_id": 0})
    weather = await db.weather_records.find_one({"id": "WX-PUNE-01"}, {"_id": 0})
    shelters = await list_shelters(limit=5)
    own_reports = await db.incidents.find({"reporter_id": member["user_id"]}, {"_id": 0}).sort("created_at", -1).to_list(25)
    nearby = await db.incidents.find({"$or": [{"verified": True}, {"data_origin": "sample"}]}, INCIDENT_MAP_PROJECTION).sort("created_at", -1).limit(8).to_list(8)
    return {"risk": risk, "weather": weather, "shelters": shelters, "my_reports": own_reports, "nearby_incidents": nearby}


@api_router.get("/dashboard/admin")
async def admin_dashboard(member: dict = Depends(require_role("administrator"))):
    total, active, verified, teams = await asyncio.gather(
        db.incidents.count_documents({}),
        db.incidents.count_documents({"status": {"$ne": "resolved"}}),
        db.incidents.count_documents({"verified": True}),
        db.rescue_teams.count_documents({"status": "available"}),
    )
    critical = await db.risk_assessments.count_documents({"score": {"$gte": 80}})
    incidents = await db.incidents.find({}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    rescue_teams = await db.rescue_teams.find({}, {"_id": 0}).to_list(100)
    risks = await db.risk_assessments.find({}, {"_id": 0}).sort("assessed_at", -1).limit(20).to_list(20)
    return {"metrics": {"total_incidents": total, "active_emergencies": active, "critical_locations": critical, "verified_reports": verified, "available_teams": teams}, "incidents": incidents, "rescue_teams": rescue_teams, "risks": risks}


@api_router.get("/dashboard/rescue")
async def rescue_dashboard(member: dict = Depends(require_role("rescue", "administrator"))):
    team_id = member.get("team_id")
    query = {} if member["role"] == "administrator" else {"assigned_team_id": team_id or "__no_rescue_team__"}
    incidents = await db.incidents.find(query, {"_id": 0}).sort("created_at", -1).to_list(100)
    resources = await db.emergency_resources.find({} if member["role"] == "administrator" else {"team_id": team_id}, {"_id": 0}).to_list(100)
    team = await db.rescue_teams.find_one({"id": team_id}, {"_id": 0}) if team_id else None
    return {"team": team, "incidents": incidents, "resources": resources}


@api_router.get("/map-data")
async def map_data(member: dict = Depends(current_member)):
    incidents = await db.incidents.find({"$or": [{"verified": True}, {"data_origin": "sample"}, {"reporter_id": member["user_id"]}]}, INCIDENT_MAP_PROJECTION).to_list(250)
    shelters = await list_shelters()
    risks = await db.risk_assessments.find({}, {"_id": 0}).to_list(100)
    return {"incidents": incidents, "shelters": shelters, "risks": risks}


@api_router.get("/shelters")
async def get_shelters(member: dict = Depends(current_member)):
    shelters = await list_shelters()
    totals = {
        "shelters": len(shelters),
        "capacity": sum(item["capacity"] for item in shelters),
        "occupied": sum(item["occupied"] for item in shelters),
        "available_spaces": sum(item["available_spaces"] for item in shelters),
        "full": sum(1 for item in shelters if item["availability_status"] == "full"),
    }
    return {"shelters": shelters, "totals": totals, "can_manage": member["role"] == "administrator"}


@api_router.patch("/shelters/{shelter_id}")
async def update_shelter_capacity(shelter_id: str, body: ShelterCapacityIn, admin: dict = Depends(require_role("administrator"))):
    await enforce_rate_limit(admin["user_id"], "shelter:update", limit=60, window_seconds=300)
    existing = await db.shelters.find_one({"id": shelter_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Shelter not found")
    previous = shelter_view(existing)
    update = {
        "capacity": body.capacity,
        "occupied": body.occupied,
        "available_spaces": body.capacity - body.occupied,
        "updated_at": utc_now(),
        "updated_by": admin["user_id"],
        "capacity_source": "administrator_update",
    }
    await db.shelters.update_one({"id": shelter_id}, {"$set": update})
    await record_audit(
        "shelter:capacity_update", shelter_id, admin["user_id"],
        {"before": {"capacity": previous["capacity"], "occupied": previous["occupied"]}, "after": {"capacity": body.capacity, "occupied": body.occupied}},
        resource_type="shelter",
    )
    return shelter_view(await db.shelters.find_one({"id": shelter_id}, {"_id": 0}))


@api_router.post("/incidents", status_code=201)
async def create_incident(
    disaster_type: str = Form(...),
    description: str = Form(..., min_length=10, max_length=1500),
    location_name: str = Form(..., min_length=2, max_length=160),
    latitude: float = Form(..., ge=-90, le=90),
    longitude: float = Form(..., ge=-180, le=180),
    severity: str = Form(...),
    photo: UploadFile | None = File(default=None),
    member: dict = Depends(current_member),
):
    await enforce_rate_limit(member["user_id"], "incident:create", limit=20, window_seconds=600)
    description = description.strip()
    location_name = location_name.strip()
    if len(description) < 10 or len(location_name) < 2:
        raise HTTPException(status_code=422, detail="Description and location must contain meaningful text")
    allowed_types = {"Flood", "Landslide", "Extreme Rainfall", "Infrastructure Damage", "Other"}
    if disaster_type not in allowed_types or severity not in {"Low", "Moderate", "High", "Critical"}:
        raise HTTPException(status_code=422, detail="Invalid disaster type or severity")
    photo_id = None
    if photo and photo.filename:
        allowed_mimes = {"image/jpeg", "image/png", "image/webp"}
        if photo.content_type not in allowed_mimes:
            raise HTTPException(status_code=422, detail="Photo must be JPG, PNG or WEBP")
        data = await photo.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Photo must be smaller than 8 MB")
        detected_type = verified_image_type(data)
        if not detected_type or detected_type != photo.content_type:
            raise HTTPException(status_code=422, detail="Photo content does not match a valid JPG, PNG or WEBP image")
        try:
            stored = await asyncio.to_thread(put_object, member["user_id"], data, detected_type)
        except Exception as exc:
            logger.error("Photo upload failed: %s", exc)
            raise HTTPException(status_code=503, detail="Photo storage is temporarily unavailable")
        photo_id = str(uuid.uuid4())
        file_doc = {"id": photo_id, "owner_id": member["user_id"], "storage_path": stored["path"], "original_filename": photo.filename, "content_type": detected_type, "size": stored.get("size", len(data)), "is_deleted": False, "retention_days": EVIDENCE_RETENTION_DAYS, "created_at": utc_now()}
        await db.files.insert_one(file_doc)
    incident_id = f"DS-{datetime.now(UTC).year}-{uuid.uuid4().hex[:6].upper()}"
    incident = {"id": incident_id, "disaster_type": disaster_type, "description": description, "location_name": location_name, "latitude": latitude, "longitude": longitude, "severity": severity, "status": "reported", "verified": False, "reporter_id": member["user_id"], "reporter_name": member.get("name"), "assigned_team_id": None, "photo_id": photo_id, "created_at": utc_now(), "updated_at": utc_now(), "data_origin": "user_report"}
    await db.incidents.insert_one(incident)
    incident.pop("_id", None)
    return incident


@api_router.get("/incidents/{incident_id}")
async def get_incident(incident_id: str, member: dict = Depends(current_member)):
    scope = {} if member["role"] == "administrator" else ({"assigned_team_id": member.get("team_id") or "__no_rescue_team__"} if member["role"] == "rescue" else {"reporter_id": member["user_id"]})
    incident = await db.incidents.find_one({"id": incident_id, **scope}, {"_id": 0})
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


@api_router.patch("/incidents/{incident_id}/status")
async def update_incident_status(incident_id: str, body: IncidentStatusIn, member: dict = Depends(require_role("administrator", "rescue"))):
    scope = {} if member["role"] == "administrator" else {"assigned_team_id": member.get("team_id") or "__no_rescue_team__"}
    allowed_for_rescue = {"dispatching", "in_progress", "resolved"}
    if member["role"] == "rescue" and body.status not in allowed_for_rescue:
        raise HTTPException(status_code=403, detail="Rescue teams cannot set this status")
    current = await db.incidents.find_one({"id": incident_id, **scope}, {"_id": 0, "status": 1})
    if not current:
        raise HTTPException(status_code=404, detail="Incident not found")
    rescue_transitions = {
        "dispatching": {"dispatching", "in_progress", "resolved"},
        "in_progress": {"in_progress", "resolved"},
        "resolved": {"resolved"},
    }
    if member["role"] == "rescue" and body.status not in rescue_transitions.get(current.get("status"), set()):
        raise HTTPException(status_code=409, detail="Rescue teams cannot reopen or reverse an incident workflow")
    update = {"status": body.status, "updated_at": utc_now()}
    if body.status in {"verified", "dispatching", "in_progress", "resolved"}:
        update["verified"] = True
    operation: dict = {"$set": update}
    if body.status == "resolved":
        update["resolved_at"] = utc_now()
    else:
        operation["$unset"] = {"resolved_at": ""}
    result = await db.incidents.update_one({"id": incident_id, **scope}, operation)
    if not result.matched_count:
        raise HTTPException(status_code=404, detail="Incident not found")
    return await db.incidents.find_one({"id": incident_id}, {"_id": 0})


@api_router.patch("/incidents/{incident_id}/assign")
async def assign_incident(incident_id: str, body: AssignmentIn, member: dict = Depends(require_role("administrator"))):
    if body.team_id:
        team = await db.rescue_teams.find_one({"id": body.team_id}, {"_id": 0})
        if not team:
            raise HTTPException(status_code=422, detail="Rescue team not found")
        update = {"assigned_team_id": body.team_id, "status": "dispatching", "verified": True, "updated_at": utc_now()}
    else:
        update = {"assigned_team_id": None, "status": "verified", "verified": True, "updated_at": utc_now()}
    result = await db.incidents.update_one({"id": incident_id}, {"$set": update, "$unset": {"resolved_at": ""}})
    if not result.matched_count:
        raise HTTPException(status_code=404, detail="Incident not found")
    return await db.incidents.find_one({"id": incident_id}, {"_id": 0})


@api_router.get("/files/{file_id}/download")
async def download_file(file_id: str, member: dict = Depends(current_member)):
    await enforce_rate_limit(member["user_id"], "file:download", limit=60, window_seconds=60)
    record = await db.files.find_one({"id": file_id, "is_deleted": False}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="File not found")
    incident = await db.incidents.find_one({"photo_id": file_id}, {"_id": 0})
    if not incident:
        raise HTTPException(status_code=404, detail="File not found")
    allowed = member["role"] == "administrator" or incident.get("reporter_id") == member["user_id"] or (member["role"] == "rescue" and bool(member.get("team_id")) and incident.get("assigned_team_id") == member.get("team_id"))
    if not allowed:
        raise HTTPException(status_code=404, detail="File not found")
    try:
        data, content_type = await asyncio.to_thread(get_object, record["storage_path"])
    except Exception as exc:
        logger.error("Evidence retrieval failed for %s: %s", file_id, exc)
        raise HTTPException(status_code=503, detail="Evidence storage is temporarily unavailable")
    return Response(content=data, media_type=record.get("content_type", content_type))


@api_router.delete("/files/{file_id}")
async def delete_evidence(file_id: str, admin: dict = Depends(require_role("administrator"))):
    await enforce_rate_limit(admin["user_id"], "file:delete", limit=20, window_seconds=300)
    return await soft_delete_evidence(file_id, admin["user_id"], "administrator_manual_deletion")


@api_router.post("/cron/evidence-retention", status_code=202)
async def evidence_retention_cron(
    body: CronEnvelope,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
    webhook_id: str | None = Header(default=None, alias="X-Webhook-Id"),
):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    expected = os.environ.get("WEBHOOK_CRON_SECRET", "")
    supplied = authorization[7:] if authorization and authorization.lower().startswith("bearer ") else ""
    if not expected or not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")
    run_id = webhook_id or body.run_id
    try:
        await db.cron_runs.insert_one({
            "run_id": run_id,
            "schedule_id": body.schedule_id,
            "status": "queued",
            "created_at": utc_now(),
        })
    except DuplicateKeyError:
        return {"accepted": True, "duplicate": True}
    background_tasks.add_task(process_evidence_retention, run_id)
    return {"accepted": True, "duplicate": False}


@api_router.post("/risk/assessments", status_code=201)
async def create_risk_assessment(body: RiskInput, member: dict = Depends(require_role("administrator"))):
    result = calculate_risk(body.rainfall_mm, body.weather_condition, body.terrain_risk, body.drainage_saturation, body.historical_incidents).as_dict()
    document = {"id": f"RISK-{uuid.uuid4().hex[:8].upper()}", **body.model_dump(), **result, "assessed_at": utc_now(), "data_origin": "operator_assessment"}
    await db.risk_assessments.insert_one(document)
    document.pop("_id", None)
    return document


@api_router.get("/users")
async def list_users(admin: dict = Depends(require_role("administrator"))):
    users = await db.users.find(IN_ENV, {"_id": 0}).sort("created_at", -1).to_list(1000)
    return {"roles": [role for role in ROLES if RANK[role] <= RANK[admin["role"]]], "users": [{**user, "role": effective_role(user.get("role"))} for user in users]}


@api_router.patch("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, admin: dict = Depends(require_role("administrator"))):
    if body.role not in ROLES or RANK[body.role] > RANK[admin["role"]]:
        raise HTTPException(status_code=403, detail="Role cannot be granted")
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if effective_role(target.get("role")) == "administrator" and body.role != "administrator" and await db.users.count_documents({"role": "administrator", **IN_ENV}) <= 1:
        raise HTTPException(status_code=409, detail="At least one administrator must remain")
    update = {"role": body.role}
    if body.role == "rescue" and not target.get("team_id"):
        team = await db.rescue_teams.find_one({}, {"_id": 0, "id": 1})
        update["team_id"] = team["id"] if team else None
    if body.role == "citizen":
        update["team_id"] = None
    await db.users.update_one({"user_id": user_id}, {"$set": update})
    return {"user_id": user_id, **update}


@api_router.get("/assistant/history")
async def assistant_history(limit: int = Query(30, ge=1, le=100), member: dict = Depends(current_member)):
    messages = await db.chat_messages.find({"user_id": member["user_id"]}, {"_id": 0}).sort("created_at", -1).limit(limit).to_list(limit)
    messages.reverse()
    return messages


@api_router.post("/assistant/chat")
async def assistant_chat(body: ChatIn, member: dict = Depends(current_member)):
    await enforce_rate_limit(member["user_id"], "assistant:chat", limit=30, window_seconds=300)
    history = await db.chat_messages.find({"user_id": member["user_id"], "conversation_id": body.conversation_id}, {"_id": 0}).sort("created_at", -1).limit(8).to_list(8)
    history.reverse()
    language_name = {"en": "English", "hi": "Hindi", "mr": "Marathi"}[body.language]
    context = "\n".join(f"{item['role']}: {item['content']}" for item in history)
    system_message = f"""You are AI DisasterShield's emergency preparedness assistant. Respond in {language_name}. Give calm, concise, actionable safety guidance for floods, landslides, extreme rainfall and disaster readiness. Use short headings and numbered steps. Never invent official alerts, emergency numbers, rescue dispatches, weather observations, or authority instructions. Never claim a rescue team has been contacted. State that users should follow verified local authority guidance and use their locally published emergency services. This is educational guidance, not a live alert or dispatch service."""
    chat = LlmChat(api_key=os.environ["EMERGENT_LLM_KEY"], session_id=f"{member['user_id']}:{body.conversation_id}:{uuid.uuid4()}", system_message=system_message).with_model("openai", "gpt-5.6-terra")
    prompt = f"Recent conversation:\n{context or '(none)'}\n\nUser question: {body.message}"

    async def stream():
        chunks = []
        try:
            async for event in chat.stream_message(UserMessage(text=prompt)):
                if isinstance(event, TextDelta):
                    chunks.append(event.content)
                    yield f"data: {json.dumps({'delta': event.content})}\n\n"
                elif isinstance(event, StreamDone):
                    break
            answer = "".join(chunks).strip()
            timestamp = utc_now()
            await db.chat_messages.insert_many([
                {"id": str(uuid.uuid4()), "user_id": member["user_id"], "conversation_id": body.conversation_id, "role": "user", "content": body.message, "language": body.language, "created_at": timestamp},
                {"id": str(uuid.uuid4()), "user_id": member["user_id"], "conversation_id": body.conversation_id, "role": "assistant", "content": answer, "language": body.language, "created_at": utc_now()},
            ])
            yield f"data: {json.dumps({'done': True})}\n\n"
        except Exception as exc:
            logger.error("Assistant error: %s", exc)
            yield f"data: {json.dumps({'error': 'Guidance service is temporarily unavailable. Please use verified local authority guidance.'})}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


app.include_router(api_router)
app.include_router(clerk_router)
cors_origins = trusted_origins()
if not cors_origins:
    # Same-origin requests still work; only cross-origin browser calls are refused.
    logger.warning("No trusted cross-origin hosts configured; cross-origin requests will be refused")
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-Webhook-Id", "X-Webhook-Timestamp"],
)

