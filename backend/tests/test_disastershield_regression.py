"""Public API, role authorization, incident evidence, risk, and real multilingual assistant regression."""
import base64
import json
import uuid
from pathlib import Path

import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient

FRONT = dotenv_values('/app/frontend/.env')
CONF = dotenv_values('/app/backend/.env')
BASE_URL = FRONT['REACT_APP_BACKEND_URL'].rstrip('/')
AUTH_FILE = Path('/app/backend/tests/.private_auth.json')
ACCOUNTS = {role: f'{role}+clerk_test@disastershield.dev' for role in ('admin', 'citizen', 'rescue')}
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGNk+PCfgYGBiYGBgYGBAQAWXwHzTCBuQwAAAABJRU5ErkJggg==')


def prepare_auth():
    auth = {}
    headers = {'Authorization': f"Bearer {CONF['CLERK_SECRET_KEY']}"}
    for role, email in ACCOUNTS.items():
        users = requests.get('https://api.clerk.com/v1/users', params={'email_address': email}, headers=headers, timeout=30)
        users.raise_for_status()
        uid = users.json()[0]['id']
        session = requests.post('https://api.clerk.com/v1/sessions', headers=headers, json={'user_id': uid}, timeout=30)
        session.raise_for_status()
        sid = session.json()['id']
        token = requests.post(f'https://api.clerk.com/v1/sessions/{sid}/tokens', headers=headers, json={}, timeout=30)
        token.raise_for_status()
        ticket = requests.post('https://api.clerk.com/v1/sign_in_tokens', headers=headers, json={'user_id': uid, 'expires_in_seconds': 1800}, timeout=30)
        ticket.raise_for_status()
        auth[role] = {'uid': uid, 'sid': sid, 'token': token.json()['jwt'], 'ticket': ticket.json()['token']}
    AUTH_FILE.write_text(json.dumps(auth))
    AUTH_FILE.chmod(0o600)
    print('Prepared three authenticated preview sessions; no secrets logged.')


@pytest.fixture(scope='module')
def auth():
    if not AUTH_FILE.exists():
        try:
            prepare_auth()
        except (requests.RequestException, KeyError, IndexError) as exc:
            pytest.skip(f'Preview authentication unavailable: {type(exc).__name__}')
    return json.loads(AUTH_FILE.read_text())


def api(auth, role, method, path, **kwargs):
    refresh = requests.post(f"https://api.clerk.com/v1/sessions/{auth[role]['sid']}/tokens", headers={'Authorization': f"Bearer {CONF['CLERK_SECRET_KEY']}"}, json={}, timeout=30)
    refresh.raise_for_status()
    auth[role]['token'] = refresh.json()['jwt']
    return requests.request(method, BASE_URL + '/api' + path, headers={'Authorization': 'Bearer ' + auth[role]['token']}, timeout=120, **kwargs)


@pytest.fixture(scope='module')
def records(auth):
    created = {'incidents': [], 'risk_assessments': [], 'files': [], 'chat_messages': []}
    yield created
    client = MongoClient(CONF['MONGO_URL'])
    database = client[CONF['DB_NAME']]
    # Retain exact uploaded object paths before removing this run's metadata.
    artifact = Path('/app/test_reports/iteration4_storage_objects.json')
    uploaded = json.loads(artifact.read_text()) if artifact.exists() else []
    for file_id in created['files']:
        document = database.files.find_one({'id': file_id}, {'_id': 0})
        if document and not any(item['id'] == file_id for item in uploaded):
            uploaded.append(document)
    artifact.write_text(json.dumps(uploaded, indent=2))
    for collection, ids in created.items():
        for record_id in ids:
            database[collection].delete_one({'id': record_id})
    client.close()


@pytest.fixture(scope='module')
def incident(auth, records):
    payload = {'disaster_type': 'Flood', 'description': 'TEST_Independent regression waterlogging report', 'location_name': 'TEST_Pune Regression', 'latitude': 18.52, 'longitude': 73.85, 'severity': 'High'}
    response = api(auth, 'citizen', 'POST', '/incidents', data=payload, files={'photo': ('TEST_evidence.png', PNG, 'image/png')})
    assert response.status_code == 201, response.text
    result = response.json()
    records['incidents'].append(result['id'])
    records['files'].append(result['photo_id'])
    return result


def test_health():
    r = requests.get(BASE_URL + '/api/health', timeout=30)
    assert r.status_code == 200 and r.json()['status'] == 'operational'


def test_public_overview():
    r = requests.get(BASE_URL + '/api/public/overview', timeout=30)
    assert r.status_code == 200
    d = r.json()
    assert 'Demonstration' in d['disclaimer'] and len(d['risks']) >= 3
    assert all(x['data_origin'] == 'sample' for x in d['incidents'])


def test_anonymous_protected():
    r = requests.get(BASE_URL + '/api/dashboard/admin', timeout=30)
    assert r.status_code == 401 and r.json()['detail'] == 'Not signed in'


def test_role_dashboards(auth):
    for role, dashboard in [('admin', 'admin'), ('citizen', 'citizen'), ('rescue', 'rescue')]:
        me = api(auth, role, 'GET', '/me')
        assert me.status_code == 200 and me.json()['role'] == ('administrator' if role == 'admin' else role)
        r = api(auth, role, 'GET', '/dashboard/' + dashboard)
        assert r.status_code == 200, r.text
        d = r.json()
        if role == 'citizen':
            assert d['weather']['data_origin'] == 'sample' and len(d['risk']['factors']) == 5 and len(d['shelters']) >= 1
        elif role == 'admin':
            assert isinstance(d['metrics']['total_incidents'], int) and d['rescue_teams']
        else:
            assert d['team']['id'] and d['resources']


def test_citizen_forbidden_admin(auth):
    r = api(auth, 'citizen', 'GET', '/dashboard/admin')
    assert r.status_code == 403 and 'not permitted' in r.json()['detail']


def test_upload_read_persistence(auth, incident):
    r = api(auth, 'citizen', 'GET', '/incidents/' + incident['id'])
    assert r.status_code == 200 and r.json()['description'] == incident['description']
    assert r.json()['photo_id'] and incident['id'].startswith('DS-')
    image = api(auth, 'citizen', 'GET', '/files/' + incident['photo_id'] + '/download')
    assert image.status_code == 200 and image.content == PNG


def test_unrelated_incident_and_evidence_hidden(auth, incident):
    for path in ['/incidents/' + incident['id'], '/files/' + incident['photo_id'] + '/download']:
        r = api(auth, 'rescue', 'GET', path)
        assert r.status_code == 404 and 'not found' in r.json()['detail']


def test_rescue_unassigned_update_hidden(auth, incident):
    r = api(auth, 'rescue', 'PATCH', '/incidents/' + incident['id'] + '/status', json={'status': 'in_progress'})
    assert r.status_code == 404 and r.json()['detail'] == 'Incident not found'


def test_admin_status_assignment_rescue_persistence(auth, incident):
    rid = incident['id']
    status = api(auth, 'admin', 'PATCH', f'/incidents/{rid}/status', json={'status': 'verified'})
    assert status.status_code == 200 and status.json()['verified'] is True
    team = api(auth, 'rescue', 'GET', '/dashboard/rescue').json()['team']['id']
    assign = api(auth, 'admin', 'PATCH', f'/incidents/{rid}/assign', json={'team_id': team})
    assert assign.status_code == 200 and assign.json()['assigned_team_id'] == team
    read = api(auth, 'rescue', 'GET', '/incidents/' + rid)
    assert read.status_code == 200 and read.json()['status'] == 'dispatching'
    evidence = api(auth, 'rescue', 'GET', '/files/' + incident['photo_id'] + '/download')
    assert evidence.status_code == 200 and evidence.content == PNG
    for status in ['in_progress', 'resolved']:
        update = api(auth, 'rescue', 'PATCH', f'/incidents/{rid}/status', json={'status': status})
        assert update.status_code == 200 and update.json()['status'] == status
        saved = api(auth, 'citizen', 'GET', '/incidents/' + rid)
        assert saved.json()['status'] == status


def test_citizen_cannot_update(auth, incident):
    r = api(auth, 'citizen', 'PATCH', '/incidents/' + incident['id'] + '/status', json={'status': 'resolved'})
    assert r.status_code == 403 and 'not permitted' in r.json()['detail']


def test_map_and_users(auth):
    map_response = api(auth, 'admin', 'GET', '/map-data')
    assert map_response.status_code == 200 and map_response.json()['shelters']
    users = api(auth, 'admin', 'GET', '/users')
    assert users.status_code == 200 and 'citizen' in users.json()['roles'] and len(users.json()['users']) >= 3


def test_risk_assessment_persistence(auth, records):
    payload = {'location': 'TEST_Regression Risk', 'latitude': 18.52, 'longitude': 73.85, 'rainfall_mm': 150, 'weather_condition': 'heavy_rain', 'terrain_risk': 1, 'drainage_saturation': 1, 'historical_incidents': 10}
    r = api(auth, 'admin', 'POST', '/risk/assessments', json=payload)
    assert r.status_code == 201, r.text
    result = r.json()
    records['risk_assessments'].append(result['id'])
    assert result['score'] == 100 and result['level'] == 'Critical' and len(result['factors']) == 5
    saved = api(auth, 'admin', 'GET', '/map-data')
    assert any(x['id'] == result['id'] and x['location'] == payload['location'] for x in saved.json()['risks'])


def test_invalid_input(auth):
    r = api(auth, 'citizen', 'POST', '/incidents', data={'disaster_type': 'Flood', 'description': 'TEST_invalid coordinates', 'location_name': 'TEST_Bad', 'latitude': 100, 'longitude': 73, 'severity': 'High'})
    assert r.status_code == 422 and isinstance(r.json()['detail'], list)


def test_citizen_other_report_and_evidence_hidden(auth, records):
    r = api(auth, 'admin', 'POST', '/incidents', data={'disaster_type': 'Other', 'description': 'TEST_Administrator owned regression incident', 'location_name': 'TEST_Other owner', 'latitude': 18.52, 'longitude': 73.85, 'severity': 'Low'}, files={'photo': ('TEST_admin.png', PNG, 'image/png')})
    assert r.status_code == 201
    incident = r.json()
    records['incidents'].append(incident['id'])
    records['files'].append(incident['photo_id'])
    for path in ['/incidents/' + incident['id'], '/files/' + incident['photo_id'] + '/download']:
        denied = api(auth, 'citizen', 'GET', path)
        assert denied.status_code == 404 and 'not found' in denied.json()['detail']


def test_invalid_image_bytes_rejected(auth, records):
    r = api(auth, 'citizen', 'POST', '/incidents', data={'disaster_type': 'Other', 'description': 'TEST_Invalid image validation regression', 'location_name': 'TEST_Image validation', 'latitude': 18.52, 'longitude': 73.85, 'severity': 'Low'}, files={'photo': ('TEST_fake.png', b'This is not an image', 'image/png')})
    if r.status_code == 201:
        records['incidents'].append(r.json()['id'])
        records['files'].append(r.json()['photo_id'])
    assert r.status_code == 422, f'Non-image bytes accepted as photo, status {r.status_code}'


def test_whitespace_report_rejected(auth, records):
    r = api(auth, 'citizen', 'POST', '/incidents', data={'disaster_type': 'Other', 'description': ' ' * 12, 'location_name': ' ' * 3, 'latitude': 18.52, 'longitude': 73.85, 'severity': 'Low'})
    if r.status_code == 201:
        records['incidents'].append(r.json()['id'])
    assert r.status_code == 422, f'Blank fields accepted after trimming: {r.text}'


def test_risk_factor_contributions_match_score():
    from backend.risk_engine import calculate_risk
    result = calculate_risk(82, 'heavy_rain', 0.35, 0.70, 4)
    total = sum(f['contribution'] for f in result.factors)
    assert total == result.score, f'Displayed factors sum to {total} but displayed score is {result.score}'


@pytest.mark.parametrize('language,message', [('en', 'TEST_ Give two short flood safety tips.'), ('hi', 'TEST_ बाढ़ सुरक्षा के दो छोटे सुझाव दें।'), ('mr', 'TEST_ पुरापासून सुरक्षित राहण्यासाठी दोन छोट्या सूचना द्या.')])
def test_real_multilingual_assistant(auth, records, language, message):
    cid = 'TEST_' + str(uuid.uuid4())
    r = api(auth, 'citizen', 'POST', '/assistant/chat', json={'message': message, 'language': language, 'conversation_id': cid})
    assert r.status_code == 200, r.text
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith('data: ')]
    assert not any('error' in e for e in events), events
    answer = ''.join(e.get('delta', '') for e in events)
    assert len(answer) > 40 and any(e.get('done') for e in events)
    if language != 'en':
        assert any('\u0900' <= char <= '\u097f' for char in answer)
    history = api(auth, 'citizen', 'GET', '/assistant/history?limit=100')
    saved = [m for m in history.json() if m['conversation_id'] == cid]
    records['chat_messages'].extend(m['id'] for m in saved)
    assert len(saved) == 2 and saved[1]['content'] == answer


if __name__ == '__main__':
    prepare_auth()