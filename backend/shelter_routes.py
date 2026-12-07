# ruff: noqa: B008
"""Shelter capacity tracker: registration, capacity/occupancy updates, team assignment,
change history, alert computation and the administrator-controlled shelter policy."""

import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.errors import DuplicateKeyError
from pydantic import BaseModel, Field, field_validator, model_validator

MAX_PEOPLE = 100000
DEFAULT_POLICY = {
    "rescue_update_scope": "assigned",      # "assigned" | "any"
    "registration": "administrator",        # "administrator" | "administrator_and_rescue"
    "alert_mode": "full_and_near",          # "full_and_near" | "full_only"
}
NEAR_FULL_PERCENT = 90
LIMITED_RATIO = 0.2


def _clean_text(value: str, label: str, minimum: int) -> str:
    value = re.sub(r"\s+", " ", value or "").strip()
    if len(value) < minimum:
        raise ValueError(f"{label} must contain at least {minimum} meaningful characters")
    return value


class ShelterCapacityIn(BaseModel):
    capacity: int = Field(ge=1, le=MAX_PEOPLE)
    occupied: int = Field(ge=0, le=MAX_PEOPLE)

    @model_validator(mode="after")
    def occupied_within_capacity(self):
        if self.occupied > self.capacity:
            raise ValueError("Occupied spaces cannot exceed total capacity")
        return self


class ShelterOccupancyIn(BaseModel):
    occupied: int = Field(ge=0, le=MAX_PEOPLE)


class ShelterAssignmentIn(BaseModel):
    team_id: str | None = Field(default=None, max_length=60)


class ShelterCreateIn(BaseModel):
    name: str = Field(max_length=120)
    address: str = Field(max_length=200)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    capacity: int = Field(ge=1, le=MAX_PEOPLE)
    occupied: int = Field(default=0, ge=0, le=MAX_PEOPLE)
    contact: str | None = Field(default=None, max_length=120)
    assigned_team_id: str | None = Field(default=None, max_length=60)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _clean_text(value, "Shelter name", 3)

    @field_validator("address")
    @classmethod
    def validate_address(cls, value: str) -> str:
        return _clean_text(value, "Address", 5)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: str | None) -> str | None:
        value = re.sub(r"\s+", " ", value or "").strip()
        return value or None

    @model_validator(mode="after")
    def occupied_within_capacity(self):
        if self.occupied > self.capacity:
            raise ValueError("Occupied spaces cannot exceed total capacity")
        return self


class ShelterPolicyIn(BaseModel):
    rescue_update_scope: Literal["assigned", "any"]
    registration: Literal["administrator", "administrator_and_rescue"]
    alert_mode: Literal["full_and_near", "full_only"]


def name_key(name: str) -> str:
    return re.sub(r"\s+", " ", name or "").strip().casefold()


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
    status = "full" if available == 0 else "limited" if ratio < LIMITED_RATIO else "available"
    return {
        **doc,
        "capacity": capacity,
        "occupied": occupied,
        "available_spaces": available,
        "occupancy_percent": round(occupied * 100 / capacity) if capacity else 100,
        "availability_status": status,
        "assigned_team_id": doc.get("assigned_team_id"),
        "is_demo": doc.get("data_origin") == "sample",
        "verified": bool(doc.get("verified", doc.get("data_origin") == "sample")),
    }


def shelter_alerts(shelters: list[dict], policy: dict) -> list[dict]:
    alerts = []
    for shelter in shelters:
        level = None
        if shelter["available_spaces"] == 0:
            level = "full"
        elif policy["alert_mode"] == "full_and_near" and shelter["occupancy_percent"] >= NEAR_FULL_PERCENT:
            level = "near_full"
        if level:
            alerts.append({
                "shelter_id": shelter["id"],
                "name": shelter["name"],
                "level": level,
                "occupancy_percent": shelter["occupancy_percent"],
                "available_spaces": shelter["available_spaces"],
                "capacity": shelter["capacity"],
                "is_demo": shelter["is_demo"],
            })
    alerts.sort(key=lambda item: (item["level"] != "full", -item["occupancy_percent"]))
    return alerts


def build_shelter_module(db, current_member, require_role, enforce_rate_limit, record_audit, utc_now):
    router = APIRouter(prefix="/api")

    async def get_policy() -> dict:
        doc = await db.settings.find_one({"id": "shelter_policy"}, {"_id": 0}) or {}
        return {key: doc.get(key, default) for key, default in DEFAULT_POLICY.items()}

    async def list_shelters(limit: int = 100) -> list[dict]:
        docs = await db.shelters.find({}, {"_id": 0}).sort("name", 1).limit(limit).to_list(limit)
        return [shelter_view(doc) for doc in docs]

    def can_register(member: dict, policy: dict) -> bool:
        return member["role"] == "administrator" or (member["role"] == "rescue" and policy["registration"] == "administrator_and_rescue")

    def can_update_occupancy(member: dict, shelter: dict, policy: dict) -> bool:
        if member["role"] == "administrator":
            return True
        if member["role"] != "rescue":
            return False
        if policy["rescue_update_scope"] == "any":
            return True
        return bool(member.get("team_id")) and shelter.get("assigned_team_id") == member.get("team_id")

    async def record_history(shelter: dict, change_type: str, member: dict | None, recorded_at: str | None = None) -> None:
        view = shelter_view(shelter)
        await db.shelter_history.insert_one({
            "id": str(uuid.uuid4()),
            "shelter_id": view["id"],
            "capacity": view["capacity"],
            "occupied": view["occupied"],
            "available_spaces": view["available_spaces"],
            "occupancy_percent": view["occupancy_percent"],
            "change_type": change_type,
            "actor_id": member["user_id"] if member else None,
            "actor_role": member["role"] if member else None,
            "data_origin": shelter.get("data_origin"),
            "recorded_at": recorded_at or utc_now(),
        })

    async def ensure_baseline(shelter: dict) -> None:
        """Before the first recorded change, store the shelter's prior state so the chart has a start point."""
        if not await db.shelter_history.find_one({"shelter_id": shelter["id"]}, {"_id": 1}):
            await record_history(shelter, "baseline", None, shelter.get("updated_at") or shelter.get("created_at") or utc_now())

    async def load_shelter(shelter_id: str) -> dict:
        shelter = await db.shelters.find_one({"id": shelter_id}, {"_id": 0})
        if not shelter:
            raise HTTPException(status_code=404, detail="Shelter not found")
        return shelter

    async def valid_team(team_id: str | None) -> str | None:
        if not team_id:
            return None
        if not await db.rescue_teams.find_one({"id": team_id}, {"_id": 1}):
            raise HTTPException(status_code=422, detail="Rescue team not found")
        return team_id

    @router.get("/shelters")
    async def get_shelters(member: dict = Depends(current_member)):
        policy = await get_policy()
        shelters = await list_shelters()
        for shelter in shelters:
            shelter["can_update_occupancy"] = can_update_occupancy(member, shelter, policy)
        totals = {
            "shelters": len(shelters),
            "registered": sum(1 for item in shelters if not item["is_demo"]),
            "demo": sum(1 for item in shelters if item["is_demo"]),
            "capacity": sum(item["capacity"] for item in shelters),
            "occupied": sum(item["occupied"] for item in shelters),
            "available_spaces": sum(item["available_spaces"] for item in shelters),
            "full": sum(1 for item in shelters if item["availability_status"] == "full"),
        }
        is_admin = member["role"] == "administrator"
        teams = await db.rescue_teams.find({}, {"_id": 0, "id": 1, "name": 1, "data_origin": 1}).to_list(100) if member["role"] in ("administrator", "rescue") else []
        return {
            "shelters": shelters,
            "totals": totals,
            "alerts": shelter_alerts(shelters, policy),
            "policy": policy,
            "teams": teams,
            "member_team_id": member.get("team_id") if member["role"] == "rescue" else None,
            "permissions": {
                "can_register": can_register(member, policy),
                "can_manage_capacity": is_admin,
                "can_assign_team": is_admin,
                "can_edit_policy": is_admin,
            },
            "can_manage": is_admin,
        }

    @router.post("/shelters", status_code=201)
    async def register_shelter(body: ShelterCreateIn, member: dict = Depends(require_role("administrator", "rescue"))):
        policy = await get_policy()
        if not can_register(member, policy):
            raise HTTPException(status_code=403, detail="Your role is not permitted to register shelters")
        await enforce_rate_limit(member["user_id"], "shelter:register", limit=20, window_seconds=600)
        key = name_key(body.name)
        if await db.shelters.find_one({"$or": [{"name_key": key}, {"name": {"$regex": f"^{re.escape(body.name)}$", "$options": "i"}}]}, {"_id": 1}):
            raise HTTPException(status_code=409, detail="A shelter with this name is already registered")
        if member["role"] == "administrator":
            team_id = await valid_team(body.assigned_team_id)
        else:
            team_id = member.get("team_id") or None
        now = utc_now()
        shelter = {
            "id": f"SH-{uuid.uuid4().hex[:8].upper()}",
            "name": body.name,
            "name_key": key,
            "address": body.address,
            "latitude": body.latitude,
            "longitude": body.longitude,
            "capacity": body.capacity,
            "occupied": body.occupied,
            "available_spaces": body.capacity - body.occupied,
            "contact": body.contact,
            "assigned_team_id": team_id,
            "verified": member["role"] == "administrator",
            "data_origin": "registered",
            "capacity_source": "registration",
            "registered_by": member["user_id"],
            "registered_by_role": member["role"],
            "created_at": now,
            "updated_at": now,
            "updated_by": member["user_id"],
        }
        try:
            await db.shelters.insert_one(dict(shelter))
        except DuplicateKeyError:
            raise HTTPException(status_code=409, detail="A shelter with this name is already registered")
        await record_history(shelter, "registered", member, now)
        await record_audit("shelter:register", shelter["id"], member["user_id"], {"name": shelter["name"], "capacity": shelter["capacity"], "occupied": shelter["occupied"], "assigned_team_id": team_id}, resource_type="shelter")
        view = shelter_view(shelter)
        view["can_update_occupancy"] = can_update_occupancy(member, view, policy)
        return view

    @router.patch("/shelters/{shelter_id}")
    async def update_shelter_capacity(shelter_id: str, body: ShelterCapacityIn, admin: dict = Depends(require_role("administrator"))):
        await enforce_rate_limit(admin["user_id"], "shelter:update", limit=60, window_seconds=300)
        existing = await load_shelter(shelter_id)
        previous = shelter_view(existing)
        await ensure_baseline(existing)
        update = {
            "capacity": body.capacity,
            "occupied": body.occupied,
            "available_spaces": body.capacity - body.occupied,
            "updated_at": utc_now(),
            "updated_by": admin["user_id"],
            "capacity_source": "administrator_update",
        }
        await db.shelters.update_one({"id": shelter_id}, {"$set": update})
        updated = await load_shelter(shelter_id)
        await record_history(updated, "capacity_update", admin, update["updated_at"])
        await record_audit(
            "shelter:capacity_update", shelter_id, admin["user_id"],
            {"before": {"capacity": previous["capacity"], "occupied": previous["occupied"]}, "after": {"capacity": body.capacity, "occupied": body.occupied}},
            resource_type="shelter",
        )
        return shelter_view(updated)

    @router.patch("/shelters/{shelter_id}/occupancy")
    async def update_shelter_occupancy(shelter_id: str, body: ShelterOccupancyIn, member: dict = Depends(require_role("administrator", "rescue"))):
        policy = await get_policy()
        existing = await load_shelter(shelter_id)
        if not can_update_occupancy(member, existing, policy):
            raise HTTPException(status_code=403, detail="This shelter is not assigned to your rescue team")
        await enforce_rate_limit(member["user_id"], "shelter:occupancy", limit=120, window_seconds=300)
        previous = shelter_view(existing)
        if body.occupied > previous["capacity"]:
            raise HTTPException(status_code=422, detail=f"Occupied spaces cannot exceed total capacity ({previous['capacity']})")
        await ensure_baseline(existing)
        now = utc_now()
        source = "administrator_update" if member["role"] == "administrator" else "rescue_update"
        # The capacity guard keeps the update valid even if capacity changed concurrently.
        result = await db.shelters.update_one(
            {"id": shelter_id, "capacity": {"$gte": body.occupied}},
            [{"$set": {"occupied": body.occupied, "available_spaces": {"$subtract": ["$capacity", body.occupied]}, "updated_at": now, "updated_by": member["user_id"], "capacity_source": source}}],
        )
        if not result.matched_count:
            raise HTTPException(status_code=409, detail="Shelter capacity changed; reload and try again")
        updated = await load_shelter(shelter_id)
        await record_history(updated, "occupancy_update", member, now)
        await record_audit("shelter:occupancy_update", shelter_id, member["user_id"], {"role": member["role"], "before": previous["occupied"], "after": body.occupied}, resource_type="shelter")
        view = shelter_view(updated)
        view["can_update_occupancy"] = True
        return view

    @router.patch("/shelters/{shelter_id}/assignment")
    async def assign_shelter_team(shelter_id: str, body: ShelterAssignmentIn, admin: dict = Depends(require_role("administrator"))):
        await enforce_rate_limit(admin["user_id"], "shelter:assign", limit=60, window_seconds=300)
        existing = await load_shelter(shelter_id)
        team_id = await valid_team(body.team_id)
        await db.shelters.update_one({"id": shelter_id}, {"$set": {"assigned_team_id": team_id, "updated_at": utc_now()}})
        await record_audit("shelter:team_assignment", shelter_id, admin["user_id"], {"before": existing.get("assigned_team_id"), "after": team_id}, resource_type="shelter")
        return shelter_view(await load_shelter(shelter_id))

    @router.patch("/shelters/{shelter_id}/verify")
    async def verify_shelter(shelter_id: str, admin: dict = Depends(require_role("administrator"))):
        await enforce_rate_limit(admin["user_id"], "shelter:verify", limit=60, window_seconds=300)
        await load_shelter(shelter_id)
        now = utc_now()
        await db.shelters.update_one({"id": shelter_id}, {"$set": {"verified": True, "verified_by": admin["user_id"], "verified_at": now}})
        await record_audit("shelter:verify", shelter_id, admin["user_id"], {}, resource_type="shelter")
        return shelter_view(await load_shelter(shelter_id))

    @router.get("/shelters/{shelter_id}/history")
    async def shelter_history(shelter_id: str, limit: int = Query(100, ge=1, le=500), member: dict = Depends(current_member)):
        shelter = shelter_view(await load_shelter(shelter_id))
        entries = await db.shelter_history.find({"shelter_id": shelter_id}, {"_id": 0, "actor_id": 0}).sort("recorded_at", -1).limit(limit).to_list(limit)
        entries.reverse()
        if not entries:
            entries = [{
                "shelter_id": shelter_id, "capacity": shelter["capacity"], "occupied": shelter["occupied"],
                "available_spaces": shelter["available_spaces"], "occupancy_percent": shelter["occupancy_percent"],
                "change_type": "current", "actor_role": None, "data_origin": shelter.get("data_origin"),
                "recorded_at": shelter.get("updated_at") or utc_now(),
            }]
        return {"shelter_id": shelter_id, "name": shelter["name"], "is_demo": shelter["is_demo"], "entries": entries}

    @router.get("/shelters/policy")
    async def read_policy(member: dict = Depends(current_member)):
        return await get_policy()

    @router.put("/shelters/policy")
    async def update_policy(body: ShelterPolicyIn, admin: dict = Depends(require_role("administrator"))):
        await enforce_rate_limit(admin["user_id"], "shelter:policy", limit=20, window_seconds=300)
        before = await get_policy()
        policy = body.model_dump()
        await db.settings.update_one({"id": "shelter_policy"}, {"$set": {**policy, "id": "shelter_policy", "updated_at": utc_now(), "updated_by": admin["user_id"]}}, upsert=True)
        await record_audit("shelter:policy_update", "shelter_policy", admin["user_id"], {"before": before, "after": policy}, resource_type="settings")
        return policy

    return router, list_shelters
