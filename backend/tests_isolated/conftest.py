import asyncio
import base64
import io
import os
import socket
import uuid

import pytest
from fastapi import Header
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from PIL import Image

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:27017")
os.environ.setdefault("DB_NAME", "ai_disastershield_isolated_tests")
os.environ.setdefault("CORS_ORIGINS", "https://isolated.test")
os.environ.setdefault("CLERK_PUBLISHABLE_KEY", "pk_test_" + base64.urlsafe_b64encode(b"isolated.clerk.accounts.dev$").decode().rstrip("="))
os.environ.setdefault("CLERK_SECRET_KEY", "isolated-clerk-secret-not-valid")
os.environ.setdefault("EMERGENT_LLM_KEY", "isolated-llm-key-not-valid")
os.environ.setdefault("ADMIN_EMAIL", "owner@isolated.test")

from backend import server
from backend.authz import ENV
from backend.seed_data import seed_demo_data


def run(coroutine):
    return asyncio.run(coroutine)


def png_bytes() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (8, 8), "#00f0ff").save(output, format="PNG")
    return output.getvalue()


@pytest.fixture(scope="session", autouse=True)
def deny_outbound_network():
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def blocked(*_args, **_kwargs):
        raise AssertionError("Outbound network access is forbidden in isolated tests")

    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    try:
        yield
    finally:
        socket.socket.connect = original_connect
        socket.socket.connect_ex = original_connect_ex


@pytest.fixture
def isolated_app(monkeypatch):
    mongo_client = AsyncMongoMockClient()
    database = mongo_client["ai_disastershield_isolated_tests"]
    object_store = {}

    run(seed_demo_data(database))
    run(database.users.insert_many([
        {"user_id": "isolated-admin", "email": "admin@test.invalid", "name": "Admin Test", "role": "administrator", "env": ENV, "created_at": server.utc_now()},
        {"user_id": "isolated-citizen", "email": "citizen@test.invalid", "name": "Citizen Test", "role": "citizen", "env": ENV, "created_at": server.utc_now()},
        {"user_id": "isolated-rescue", "email": "rescue@test.invalid", "name": "Rescue Test", "role": "rescue", "team_id": "TEAM-01", "env": ENV, "created_at": server.utc_now()},
    ]))

    def fake_put(user_id, data, content_type):
        extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[content_type]
        path = f"ai-disastershield/uploads/{user_id}/{uuid.uuid4()}.{extension}"
        object_store[path] = (bytes(data), content_type)
        return {"path": path, "size": len(data)}

    def fake_get(path):
        if path not in object_store:
            raise FileNotFoundError(path)
        return object_store[path]

    async def fake_member(
        x_test_role: str = Header(default="citizen"),
        x_test_user: str = Header(default="isolated-citizen"),
    ):
        team_id = "TEAM-01" if x_test_role == "rescue" else None
        return {"user_id": x_test_user, "name": f"{x_test_role.title()} Test", "email": f"{x_test_user}@test.invalid", "role": x_test_role, "team_id": team_id, "env": ENV}

    monkeypatch.setattr(server, "db", database)
    monkeypatch.setattr(server, "client", mongo_client)
    monkeypatch.setattr(server, "put_object", fake_put)
    monkeypatch.setattr(server, "get_object", fake_get)
    monkeypatch.setenv("WEBHOOK_CRON_SECRET", "isolated-cron-secret")
    server.app.dependency_overrides[server.current_member] = fake_member

    client = TestClient(server.app)

    def headers(role="citizen", user=None):
        default_user = {"administrator": "isolated-admin", "citizen": "isolated-citizen", "rescue": "isolated-rescue"}[role]
        return {"X-Test-Role": role, "X-Test-User": user or default_user}

    yield {"client": client, "db": database, "objects": object_store, "headers": headers, "run": run, "png": png_bytes}

    server.app.dependency_overrides.clear()
    mongo_client.close()