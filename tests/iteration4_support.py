"""Prepare isolated Clerk sessions; remove exact run-created records and revoke known sessions only."""
import json
import sys
from pathlib import Path

import requests
from pymongo import MongoClient

sys.path.insert(0, '/app/backend/tests')
from test_disastershield_regression import AUTH_FILE, CONF, api, prepare_auth

MANIFEST = Path('/app/test_reports/iteration4_cleanup.json')


def prepare():
    previous = json.loads(AUTH_FILE.read_text()) if AUTH_FILE.exists() else {}
    manifest = {'preexisting_auth_file': AUTH_FILE.exists(), 'sessions': [m['sid'] for m in previous.values()], 'incidents': [], 'browser_sessions': [], 'revoked': []}
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    prepare_auth()
    auth = json.loads(AUTH_FILE.read_text())
    manifest['sessions'].extend(m['sid'] for m in auth.values())
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    with MongoClient(CONF['MONGO_URL']) as client:
        uid = auth['citizen']['uid']
        rows = list(client[CONF['DB_NAME']].rate_limits.find({'user_id': uid}, {'_id': 0, 'action': 1, 'count': 1, 'id': 1}))
        print('Existing citizen quota counts:', [(r['action'], r['count']) for r in rows])
    print('Prepared fresh sessions and saved exact session ids for teardown; no tokens logged.')


def create_ui_incident():
    auth = json.loads(AUTH_FILE.read_text())
    response = api(auth, 'citizen', 'POST', '/incidents', data={'disaster_type': 'Other', 'description': 'TEST_Iteration4 pending operation isolation', 'location_name': 'TEST_Iteration4 UI', 'latitude': 18.52, 'longitude': 73.85, 'severity': 'Low'})
    assert response.status_code == 201, response.text
    manifest = json.loads(MANIFEST.read_text())
    manifest['incidents'].append(response.json()['id'])
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print('Created one isolated UI incident; id retained in cleanup manifest.')


def cleanup():
    manifest = json.loads(MANIFEST.read_text())
    with MongoClient(CONF['MONGO_URL']) as client:
        db = client[CONF['DB_NAME']]
        for rid in manifest['incidents']:
            db.incidents.delete_one({'id': rid})
            assert db.incidents.find_one({'id': rid}) is None
        manifest['db_cleanup_verified'] = True
    headers = {'Authorization': 'Bearer ' + CONF['CLERK_SECRET_KEY']}
    for sid in set(manifest['sessions'] + manifest['browser_sessions']):
        response = requests.post('https://api.clerk.com/v1/sessions/' + sid + '/revoke', headers=headers, timeout=30)
        manifest['revoked'].append({'sid': sid, 'status': response.status_code})
    AUTH_FILE.unlink(missing_ok=True)
    manifest['private_auth_absent'] = not AUTH_FILE.exists()
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print('Cleanup verified:', manifest['db_cleanup_verified'], 'auth absent:', manifest['private_auth_absent'], 'session revoke statuses:', [r['status'] for r in manifest['revoked']])


def audit_cleanup():
    manifest = json.loads(MANIFEST.read_text())
    objects = json.loads(Path('/app/test_reports/iteration4_storage_objects.json').read_text())
    with MongoClient(CONF['MONGO_URL']) as client:
        db = client[CONF['DB_NAME']]
        for item in objects:
            assert db.files.find_one({'id': item['id']}) is None
            assert db.incidents.find_one({'photo_id': item['id']}) is None
    headers = {'Authorization': 'Bearer ' + CONF['CLERK_SECRET_KEY']}
    states = []
    for sid in set(manifest['sessions'] + manifest['browser_sessions']):
        response = requests.get('https://api.clerk.com/v1/sessions/' + sid, headers=headers, timeout=30)
        response.raise_for_status()
        states.append(response.json()['status'])
    assert all(state == 'revoked' for state in states)
    assert not AUTH_FILE.exists()
    manifest['all_session_states_revoked'] = True
    manifest['uploaded_file_metadata_absent'] = True
    manifest['storage_objects_retained'] = len(objects)
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print('PASS all', len(states), 'known sessions verified revoked; all', len(objects), 'uploaded-file metadata and incident references absent. Object bytes require supported storage cleanup.')


if __name__ == '__main__':
    {'prepare': prepare, 'create-ui': create_ui_incident, 'cleanup': cleanup, 'audit': audit_cleanup}[sys.argv[1]]()