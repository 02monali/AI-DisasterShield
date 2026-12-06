"""Short-lived preview sessions and exact-id cleanup for targeted security retest."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, '/app/tests')
import iteration6_support as previous

previous.AUTH = Path('/app/tests/.iteration7_auth.json')
previous.MANIFEST = Path('/app/test_reports/iteration7_cleanup.json')
regression = previous.regression
AUTH = previous.AUTH
MANIFEST = previous.MANIFEST
regression.AUTH_FILE = AUTH
os.environ.update({k: v for k, v in regression.CONF.items() if v is not None})


def run():
    targets = [
        '/app/backend/tests/test_security_improvements.py::test_clerk_rejects_wrong_issuer_and_authorized_party',
        '/app/backend/tests/test_security_improvements.py::test_cors_is_explicit',
        '/app/backend/tests/test_security_improvements.py::test_public_health_is_minimal',
        '/app/tests/test_security_independent.py::test_schedule_contract',
        '/app/tests/test_security_independent.py::test_cors_matrix',
        '/app/tests/test_security_independent.py::test_clerk_permitted_and_missing_party',
    ]
    for name in ['test_public_overview', 'test_anonymous_protected', 'test_role_dashboards', 'test_citizen_forbidden_admin', 'test_map_and_users', 'test_invalid_input']:
        targets.append('/app/backend/tests/test_disastershield_regression.py::' + name)
    targets.append('/app/backend/tests/test_security_retest.py')
    return pytest.main(['-n', '0', '-v', '--tb=short', '--junitxml=/app/test_reports/pytest/iteration7_security.xml', *targets])


if __name__ == '__main__':
    action = sys.argv[1]
    if action == 'setup':
        previous.setup()
    elif action == 'test':
        raise SystemExit(run())
    elif action == 'cleanup':
        previous.cleanup()