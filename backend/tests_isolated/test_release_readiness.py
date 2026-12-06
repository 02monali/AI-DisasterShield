import asyncio
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from backend import server

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_guard", ROOT / "scripts/verify_release_hygiene.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def test_private_auth_artifacts_and_key_containers_are_excluded():
    assert not (ROOT / "backend/tests/.private_auth.json").exists()
    assert not (ROOT / "memory/test_credentials.md").exists()
    paths = ["backend/TEST_probe.key", "backend/TEST_probe.p12", "backend/TEST_probe.pfx"]
    ignored = subprocess.run(["git", "check-ignore", *paths], cwd=ROOT, capture_output=True, text=True, check=False)
    assert set(ignored.stdout.splitlines()) == set(paths)
    archive_paths = ["backend/credentials.json", "backend/token.json", "backend/TEST_private-auth-cache.json", "backend/TEST_service-account-prod.json", "backend/TEST_api-key-prod.json", *paths]
    attributes = subprocess.run(["git", "check-attr", "export-ignore", "--", *archive_paths], cwd=ROOT, capture_output=True, text=True, check=True)
    assert all(line.endswith(": set") for line in attributes.stdout.splitlines())


def test_clean_ci_collects_without_private_environment():
    environment = dict(os.environ)
    for key in ("MONGO_URL", "DB_NAME", "CORS_ORIGINS", "CLERK_PUBLISHABLE_KEY", "CLERK_SECRET_KEY", "EMERGENT_LLM_KEY"):
        environment.pop(key, None)
    environment["PYTHON_DOTENV_DISABLED"] = "1"
    result = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-c", str(ROOT / "pytest.ini")], cwd=ROOT, env=environment, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_release_guard_scans_large_files_and_workflow_scans_after_build(tmp_path):
    artifact = tmp_path / "TEST_large_bundle.js"
    artifact.write_bytes(b" " * 5_000_001 + b"sk-live-TEST_GENERATED_NOT_A_REAL_KEY_123456")
    assert guard.scan_file(artifact)
    workflow = (ROOT / ".github/workflows/pre-release.yml").read_text()
    assert workflow.rfind("Verify built release hygiene") > workflow.rfind("Build frontend")


def test_lifespan_closes_dependencies_on_success_and_failure(monkeypatch):
    async def exercise_success():
        calls = []
        local_client = Mock()

        async def indexes():
            calls.append("indexes")

        async def seed(_database):
            calls.append("seed")

        monkeypatch.setattr(server, "client", local_client)
        monkeypatch.setattr(server, "db", object())
        monkeypatch.setattr(server, "ensure_indexes", indexes)
        monkeypatch.setattr(server, "seed_demo_data", seed)
        monkeypatch.setattr(server, "init_storage", lambda: calls.append("storage"))
        async with server.lifespan(server.app):
            await asyncio.sleep(0)
        assert set(calls) == {"indexes", "seed", "storage"}
        local_client.close.assert_called_once()

    asyncio.run(exercise_success())

    async def exercise_failure():
        local_client = Mock()

        async def indexes():
            await asyncio.sleep(10)

        async def fail_seed(_database):
            raise RuntimeError("isolated startup failure")

        monkeypatch.setattr(server, "client", local_client)
        monkeypatch.setattr(server, "db", object())
        monkeypatch.setattr(server, "ensure_indexes", indexes)
        monkeypatch.setattr(server, "seed_demo_data", fail_seed)
        with pytest.raises(RuntimeError, match="isolated startup failure"):
            async with server.lifespan(server.app):
                pass
        local_client.close.assert_called_once()

    asyncio.run(exercise_failure())


def test_explicit_legacy_collection_skips_without_importing_live_modules():
    environment = dict(os.environ)
    environment.pop("RUN_LIVE_INTEGRATION", None)
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "backend/tests"], cwd=ROOT, env=environment, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert "test_live_suite_disabled.py" in result.stdout
    assert "Live integration tests require" in result.stdout