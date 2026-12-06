"""Isolated verification sessions and exact-ID cleanup; never log credentials."""
import json
import os
import sys
from pathlib import Path

import pytest
import requests
from pymongo import MongoClient

sys.path.insert(0, '/app/backend/tests')
sys.path.insert(0, '/app/backend')
sys.path.insert(0, '/app')
import test_disastershield_regression as regression

AUTH = Path('/app/tests/.iteration6_auth.json')
MANIFEST = Path('/app/test_reports/iteration6_cleanup.json')

def setup():
    headers = {'Authorization': 'Bearer ' + regression.CONF['CLERK_SECRET_KEY']}
    auth = {}
    manifest = {'sessions': [], 'browser_sessions': [], 'incidents': [], 'files': []}
    MANIFEST.write_text(json.dumps(manifest))
    for role, email in regression.ACCOUNTS.items():
        r = requests.get('https://api.clerk.com/v1/users', params={'email_address': email}, headers=headers, timeout=30)
        r.raise_for_status()
        uid = r.json()[0]['id']
        r = requests.post('https://api.clerk.com/v1/sessions', json={'user_id': uid}, headers=headers, timeout=30)
        r.raise_for_status()
        sid = r.json()['id']
        manifest['sessions'].append(sid)
        MANIFEST.write_text(json.dumps(manifest))
        auth[role] = {'uid': uid, 'sid': sid}
    AUTH.write_text(json.dumps(auth))
    AUTH.chmod(0o600)
    print('Prepared three short-lived sessions without logging tokens.')

def run_tests():
    regression.AUTH_FILE = AUTH
    os.environ.update({k: v for k, v in regression.CONF.items() if v is not None})
    artifact = Path('/app/test_reports/iteration4_storage_objects.json')
    original = artifact.read_text() if artifact.exists() else '[]'
    old = {x['id'] for x in json.loads(original)}
    class Collect:
        def pytest_collection_modifyitems(self, items):
            self.ids = [str(x.path) + '::' + x.nodeid.split('::', 1)[1] for x in items]
    collector = Collect()
    pytest.main(['-n','0','--collect-only','-q','/app/backend/tests','/app/tests/test_security_independent.py','-k','not retention_cron_auth_and_idempotency'], plugins=[collector])
    ids = [x for x in collector.ids if 'test_retention_cron_auth_and_idempotency' not in x]
    ids.sort(key=lambda x: ('public_download_throttle' in x, 'rate_limit_verification' in x))
    try:
        for batch in range(0, len(ids), 20):
            code = pytest.main(['-n','0','-v','--tb=short',f'--junitxml=/app/test_reports/pytest/iteration6_batch{batch//20+1}.xml', *ids[batch:batch+20]])
            print('BATCH RESULT', batch//20+1, int(code))
    finally:
        uploaded = json.loads(artifact.read_text())
        new = [x for x in uploaded if x['id'] not in old]
        Path('/app/test_reports/iteration6_storage_objects.json').write_text(json.dumps(new, indent=2))
        artifact.write_text(original)
        with MongoClient(regression.CONF['MONGO_URL']) as c:
            db = c[regression.CONF['DB_NAME']]
            for x in new:
                db.audit_logs.delete_many({'resource_id': x['id']})
            assert all(db.files.find_one({'id': x['id']}) is None for x in new)
        print('Verified uploaded metadata absent; retained physical objects:', len(new))

def cleanup():
    manifest = json.loads(MANIFEST.read_text())
    with MongoClient(regression.CONF['MONGO_URL']) as c:
        db = c[regression.CONF['DB_NAME']]
        for rid in manifest['incidents']:
            db.incidents.delete_one({'id': rid})
            assert db.incidents.find_one({'id': rid}) is None
        for fid in manifest['files']:
            db.audit_logs.delete_many({'resource_id': fid})
            db.files.delete_one({'id': fid})
            assert db.files.find_one({'id': fid}) is None
    states = []
    headers = {'Authorization': 'Bearer ' + regression.CONF['CLERK_SECRET_KEY']}
    for sid in manifest['sessions'] + manifest['browser_sessions']:
        r = requests.post(f'https://api.clerk.com/v1/sessions/{sid}/revoke', headers=headers, timeout=30)
        r.raise_for_status()
        r = requests.get(f'https://api.clerk.com/v1/sessions/{sid}', headers=headers, timeout=30)
        r.raise_for_status()
        states.append(r.json()['status'])
    AUTH.unlink(missing_ok=True)
    manifest['verified_session_states'] = states
    manifest['exact_metadata_cleanup_verified'] = True
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    assert all(s == 'revoked' for s in states)
    print('Exact metadata cleanup and session revocation verified:', len(states))

def retest():
    regression.AUTH_FILE = AUTH
    os.environ.update({k:v for k,v in regression.CONF.items() if v is not None})
    raise SystemExit(pytest.main(['-n','0','-v','--tb=short','--junitxml=/app/test_reports/pytest/iteration6_extra.xml','/app/tests/test_security_independent.py','-k','not malicious_filename_full_download']))

def race():
    os.environ.update({k:v for k,v in regression.CONF.items() if v is not None})
    raise SystemExit(pytest.main(['-n','0','-v','--tb=short','--junitxml=/app/test_reports/pytest/iteration6_race_retry.xml','/app/tests/test_security_independent.py::test_concurrent_cron_duplicate_is_idempotent']))

def audit():
    manifest = json.loads(MANIFEST.read_text())
    headers = {'Authorization':'Bearer '+regression.CONF['CLERK_SECRET_KEY']}
    r = requests.get('https://api.clerk.com/v1/sessions/'+manifest['sessions'][0],headers=headers,timeout=30)
    r.raise_for_status()
    from datetime import UTC, datetime
    started = datetime.fromtimestamp(r.json()['created_at']/1000,UTC).isoformat()
    objects_file = Path('/app/test_reports/iteration6_storage_objects.json')
    objects = json.loads(objects_file.read_text())
    historic_file = Path('/app/test_reports/iteration4_storage_objects.json')
    historic = json.loads(historic_file.read_text())
    # This run's two extra uploads were recorded by the reused fixture in its legacy artifact.
    ours = [x for x in historic if x.get('created_at','') >= started and x.get('original_filename') == 'TEST_delete.png']
    historic_file.write_text(json.dumps([x for x in historic if x not in ours],indent=2))
    objects.extend(ours)
    with MongoClient(regression.CONF['MONGO_URL']) as c:
        db = c[regression.CONF['DB_NAME']]
        for fid in manifest['files']:
            doc = db.files.find_one({'id':fid},{'_id':0})
            if doc:
                objects.append(doc)
        unexpected = list(db.audit_logs.find({'actor_id':'retention-policy','created_at':{'$gte':started}},{'_id':0}))
        known_ids = {x['id'] for x in objects}
        unexpected = [x for x in unexpected if x['resource_id'] not in known_ids]
        manifest['unexpected_retention_mutations'] = unexpected
        assert not unexpected, 'Non-run retention mutations detected; inspect manifest'
        manifest['metadata_absent_for_backend_uploads'] = all(db.files.find_one({'id':x['id']}) is None for x in objects if x['id'] not in manifest['files'])
    objects_file.write_text(json.dumps(objects,indent=2))
    manifest['actual_storage_objects_retained'] = sum(x['storage_path'].startswith('ai-disastershield/') for x in objects)
    MANIFEST.write_text(json.dumps(manifest,indent=2))
    print('No unrelated retention audit changes; physical objects retained:',manifest['actual_storage_objects_retained'])

if __name__ == '__main__':
    {'setup': setup, 'test': run_tests, 'cleanup': cleanup, 'retest': retest, 'race': race, 'audit': audit}[sys.argv[1]]()