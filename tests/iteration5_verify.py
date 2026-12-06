"""Run the post-lint public regression and revoke only this run's Clerk sessions."""
import json
import sys
from pathlib import Path

import pytest
import requests
from pymongo import MongoClient

sys.path.insert(0, '/app/backend/tests')
import test_disastershield_regression as regression


def main():
    regression.AUTH_FILE = Path('/app/tests/.iteration5_auth.json')
    artifact = Path('/app/test_reports/iteration4_storage_objects.json')
    original = artifact.read_text() if artifact.exists() else None
    existing_ids = {item['id'] for item in json.loads(original or '[]')}
    headers = {'Authorization': 'Bearer ' + regression.CONF['CLERK_SECRET_KEY']}
    sessions = []
    auth = {}
    cleanup = {'sessions': [], 'metadata_absent': False}
    result = 1
    try:
        for role, email in regression.ACCOUNTS.items():
            response = requests.get('https://api.clerk.com/v1/users', params={'email_address': email}, headers=headers, timeout=30)
            response.raise_for_status()
            uid = response.json()[0]['id']
            response = requests.post('https://api.clerk.com/v1/sessions', json={'user_id': uid}, headers=headers, timeout=30)
            response.raise_for_status()
            sid = response.json()['id']
            sessions.append(sid)
            auth[role] = {'uid': uid, 'sid': sid}
        regression.AUTH_FILE.write_text(json.dumps(auth))
        regression.AUTH_FILE.chmod(0o600)
        tests = ['health', 'public_overview', 'anonymous_protected', 'role_dashboards', 'citizen_forbidden_admin', 'upload_read_persistence', 'unrelated_incident_and_evidence_hidden', 'admin_status_assignment_rescue_persistence', 'citizen_cannot_update', 'invalid_image_bytes_rejected']
        args = ['-n', '0', '-v', '--tb=short', '--junitxml=/app/test_reports/pytest/iteration5_postlint.xml']
        args += ['/app/backend/tests/test_disastershield_regression.py::test_' + name for name in tests]
        args += ['/app/backend/tests/test_fix_verification.py', '/app/backend/tests/test_final_image_formats.py']
        result = int(pytest.main(args))
    finally:
        uploaded = json.loads(artifact.read_text()) if artifact.exists() else []
        new = [item for item in uploaded if item['id'] not in existing_ids]
        Path('/app/test_reports/iteration5_storage_objects.json').write_text(json.dumps(new, indent=2))
        if original is not None:
            artifact.write_text(original)
        elif artifact.exists():
            artifact.unlink()
        with MongoClient(regression.CONF['MONGO_URL']) as client:
            db = client[regression.CONF['DB_NAME']]
            cleanup['metadata_absent'] = all(db.files.find_one({'id': item['id']}) is None and db.incidents.find_one({'photo_id': item['id']}) is None for item in new)
        for sid in sessions:
            response = requests.post('https://api.clerk.com/v1/sessions/' + sid + '/revoke', headers=headers, timeout=30)
            status = response.status_code
            check = requests.get('https://api.clerk.com/v1/sessions/' + sid, headers=headers, timeout=30)
            check.raise_for_status()
            cleanup['sessions'].append({'sid': sid, 'revoke_status': status, 'state': check.json()['status']})
        regression.AUTH_FILE.unlink(missing_ok=True)
        cleanup['private_auth_absent'] = not regression.AUTH_FILE.exists()
        cleanup['retained_storage_objects'] = len(new)
        Path('/app/test_reports/iteration5_cleanup.json').write_text(json.dumps(cleanup, indent=2))
        print('CLEANUP:', json.dumps(cleanup))
    return result


if __name__ == '__main__':
    raise SystemExit(main())