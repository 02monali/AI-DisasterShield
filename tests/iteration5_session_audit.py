"""Audit worker-created sessions without logging credentials or changing accounts."""
import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, '/app/backend/tests')
from test_disastershield_regression import AUTH_FILE, CONF

headers = {'Authorization': 'Bearer ' + CONF['CLERK_SECRET_KEY']}
cleanup_path = Path('/app/test_reports/iteration5_cleanup.json')
cleanup = json.loads(cleanup_path.read_text())
auth = json.loads(AUTH_FILE.read_text()) if AUTH_FILE.exists() else {}
known = {item['sid'] for item in cleanup['sessions']}
for member in auth.values():
    sid = member['sid']
    if sid not in known:
        response = requests.post('https://api.clerk.com/v1/sessions/' + sid + '/revoke', headers=headers, timeout=30)
        check = requests.get('https://api.clerk.com/v1/sessions/' + sid, headers=headers, timeout=30)
        check.raise_for_status()
        cleanup['sessions'].append({'sid': sid, 'revoke_status': response.status_code, 'state': check.json()['status']})
        known.add(sid)
    response = requests.get('https://api.clerk.com/v1/sessions', params={'user_id': member['uid'], 'limit': 100}, headers=headers, timeout=30)
    response.raise_for_status()
    data = response.json()
    rows = data.get('data', []) if isinstance(data, dict) else data
    start = Path('/app/tests/iteration5_verify.py').stat().st_ctime * 1000 - 120000
    print('Recent account sessions:', [(r['id'], r['status'], r['created_at']) for r in rows if r['created_at'] >= start])
AUTH_FILE.unlink(missing_ok=True)
cleanup['private_auth_absent'] = not AUTH_FILE.exists()
cleanup_path.write_text(json.dumps(cleanup, indent=2))
assert all(s['state'] == 'revoked' for s in cleanup['sessions'])
print('PASS', len(cleanup['sessions']), 'known sessions revoked and private auth removed')