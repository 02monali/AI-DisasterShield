# Runner: loads backend env (secret never printed) and runs iteration-6 shelter verify/race tests.
import os
import sys

import pytest
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
for line in open("/app/frontend/.env"):
    if line.startswith("REACT_APP_BACKEND_URL="):
        os.environ["REACT_APP_BACKEND_URL"] = line.split("=", 1)[1].strip().strip('"')
os.environ["RUN_LIVE_INTEGRATION"] = "1"
sys.path.insert(0, "/app/backend/tests")
sys.exit(pytest.main(["/app/backend/tests/test_shelters_verify.py", "-v", "--tb=short", "-p", "no:cacheprovider", "-p", "no:xdist",
                      "--junitxml=/app/test_reports/pytest/shelters_verify.xml", *sys.argv[1:]]))
