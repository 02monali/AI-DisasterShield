# ruff: noqa: B008
import asyncio
import os
from datetime import UTC, datetime

import requests
from fastapi import Depends, HTTPException
from pymongo import ReturnDocument

try:
    from backend.clerk_auth import require_user
except ModuleNotFoundError:
    from clerk_auth import require_user

ROLES = ["administrator", "rescue", "citizen"]
DEFAULT_ROLE = "citizen"
RETIRED_ROLES = {}
RANK = {role: len(ROLES) - index for index, role in enumerate(ROLES)}
ENV = "live" if os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_") else "preview"
IN_ENV = {"env": {"$in": [ENV, None]}}

PERMISSIONS = {
    "administrator": {"incident:read:any", "incident:update:any", "incident:assign", "dashboard:admin", "user:manage", "risk:create", "file:read:any"},
    "rescue": {"incident:read:assigned", "incident:update:assigned", "dashboard:rescue", "file:read:assigned"},
    "citizen": {"incident:create", "incident:read:own", "dashboard:citizen", "file:read:own"},
}


def effective_role(role: str | None) -> str:
    role = RETIRED_ROLES.get(role, role)
    return role if role in ROLES else DEFAULT_ROLE


def fetch_clerk_identity(user_id: str) -> dict:
    response = requests.get(
        f"https://api.clerk.com/v1/users/{user_id}",
        timeout=10,
        headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "ai-disastershield"},
    )
    response.raise_for_status()
    payload = response.json()
    verified = [e for e in payload.get("email_addresses", []) if (e.get("verification") or {}).get("status") == "verified"]
    email = verified[0]["email_address"].lower() if verified else ""
    name = " ".join(part for part in [payload.get("first_name"), payload.get("last_name")] if part).strip()
    return {"email": email, "name": name or email.split("@")[0] or "DisasterShield User", "verified": bool(verified)}


def initial_role(identity: dict) -> str:
    admins = {email.strip().lower() for email in os.environ.get("ADMIN_EMAIL", "").split(",") if email.strip()}
    return "administrator" if identity["verified"] and identity["email"] in admins else DEFAULT_ROLE


def configure_authz(database):
    async def current_member(user: dict = Depends(require_user)) -> dict:
        uid = user["user_id"]
        member = await database.users.find_one({"user_id": uid}, {"_id": 0})
        if member is None or not member.get("role"):
            identity = await asyncio.to_thread(fetch_clerk_identity, uid)
            role = initial_role(identity)
            now = datetime.now(UTC).isoformat()
            member = await database.users.find_one_and_update(
                {"user_id": uid},
                {"$setOnInsert": {"user_id": uid, "role": role, "email": identity["email"], "name": identity["name"], "created_at": now, "env": ENV}},
                upsert=True,
                projection={"_id": 0},
                return_document=ReturnDocument.AFTER,
            )
        if member.get("env") != ENV:
            await database.users.update_one({"user_id": uid}, {"$set": {"env": ENV}})
        return {**member, "env": ENV, "role": effective_role(member.get("role"))}

    def require_role(*roles: str):
        async def check(member: dict = Depends(current_member)) -> dict:
            if member["role"] not in roles:
                raise HTTPException(status_code=403, detail="This action is not permitted for your role")
            return member
        return check

    def require_permission(permission: str):
        async def check(member: dict = Depends(current_member)) -> dict:
            if permission not in PERMISSIONS.get(member["role"], set()):
                raise HTTPException(status_code=403, detail="This action is not permitted for your role")
            return member
        return check

    return current_member, require_role, require_permission