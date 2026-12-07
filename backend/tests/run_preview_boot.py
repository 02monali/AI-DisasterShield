# Runner: loads backend env (secret never printed) and runs the preview boot/Clerk regression.
import os
import sys

import pytest
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
for line in open("/app/frontend/.env"):
    if line.startswith("REACT_APP_BACKEND_URL="):
        os.environ["REACT_APP_BACKEND_URL"] = line.split("=", 1)[1].strip().strip('"')
os.environ["RUN_LIVE_INTEGRATION"] = "1"
sys.exit(pytest.main(["/app/backend/tests/test_preview_boot_clerk.py", "-v", "--tb=short", "-p", "no:cacheprovider",
                      "--junitxml=/app/test_reports/pytest/preview_boot_clerk.xml", *sys.argv[1:]]))
