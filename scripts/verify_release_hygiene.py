"""Fail release preparation when tracked files or build output contain secret artifacts."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_NAMES = (
    ".private_auth.json",
    "credentials.json",
    "token.json",
    "service-account.json",
)
FORBIDDEN_SUFFIXES = (".pem", ".p12", ".pfx", ".key")
SECRET_LITERAL_PATTERNS = (
    re.compile(rb"(?i)(CLERK_SECRET_KEY|EMERGENT_LLM_KEY|WEBHOOK_CRON_SECRET)\s*[:=]\s*['\"][^'\"]+"),
    re.compile(rb"sk-(?:live|test|emergent)-[A-Za-z0-9_-]{12,}"),
)


def tracked_files() -> list[Path]:
    result = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True)
    return [ROOT / item.decode() for item in result.stdout.split(b"\0") if item]


def forbidden_path(path: Path) -> bool:
    relative = path.relative_to(ROOT).as_posix().lower()
    name = path.name.lower()
    return (
        name in FORBIDDEN_NAMES
        or "private_auth" in name
        or "service-account" in name
        or name.endswith(FORBIDDEN_SUFFIXES)
        or relative == "memory/test_credentials.md"
        or "/.env" in f"/{relative}"
    )


def scan_file(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        with path.open("rb") as handle:
            tail = b""
            while chunk := handle.read(1024 * 1024):
                content = tail + chunk
                if any(pattern.search(content) for pattern in SECRET_LITERAL_PATTERNS):
                    return True
                tail = content[-512:]
    except OSError:
        return False
    return False


def main() -> int:
    findings: list[str] = []
    for path in tracked_files():
        if not path.exists():
            continue
        if forbidden_path(path):
            findings.append(f"forbidden tracked path: {path.relative_to(ROOT)}")
            continue
        if scan_file(path):
            findings.append(f"possible literal secret in tracked file: {path.relative_to(ROOT)}")

    build = ROOT / "frontend" / "build"
    if build.exists():
        for path in build.rglob("*"):
            if path.is_file() and (forbidden_path(path) or scan_file(path)):
                findings.append(f"forbidden release artifact content: {path.relative_to(ROOT)}")

    if findings:
        print("Release hygiene check failed:")
        for finding in findings:
            print(f"- {finding}")
        return 1
    print("Release hygiene check passed: no tracked private-auth, environment, key, token, credential, or literal-secret artifacts found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())