"""Production-readiness RBAC matrix, persistence, unassignment, and content-validation checks."""
# ruff: noqa: C408, F401, F811
import uuid

import pytest
import requests
from pymongo import MongoClient
from test_disastershield_regression import BASE_URL, CONF, api, auth, records


def payload():
    return dict(disaster_type='Other', description='TEST_Readiness independent validation report', location_name='TEST_Readiness Pune', latitude=18.52, longitude=73.85, severity='Low')


def test_anonymous_matrix():
    for path in ['/me', '/map-data', '/dashboard/citizen', '/dashboard/rescue', '/users', '/assistant/history', '/incidents/TEST_missing', '/files/TEST_missing/download']:
        r = requests.get(BASE_URL + '/api' + path, timeout=30)
        assert r.status_code == 401 and r.json()['detail'] == 'Not signed in', path


def test_wrong_role_matrix(auth):
    for role, path in [('citizen', '/dashboard/rescue'), ('citizen', '/users'), ('rescue', '/dashboard/admin'), ('rescue', '/dashboard/citizen'), ('rescue', '/users')]:
        r = api(auth, role, 'GET', path)
        assert r.status_code == 403 and 'not permitted' in r.json()['detail'], (role, path)


def test_missing_resources(auth):
    for path in ['/incidents/TEST_missing', '/files/TEST_missing/download']:
        r = api(auth, 'admin', 'GET', path)
        assert r.status_code == 404 and 'not found' in r.json()['detail']


def test_unassignment_and_mongo_relationships(auth, records):
    r = api(auth, 'citizen', 'POST', '/incidents', data=payload())
    assert r.status_code == 201
    doc = r.json()
    records['incidents'].append(doc['id'])
    team = api(auth, 'rescue', 'GET', '/dashboard/rescue').json()['team']['id']
    assigned = api(auth, 'admin', 'PATCH', f"/incidents/{doc['id']}/assign", json={'team_id': team})
    assert assigned.status_code == 200 and assigned.json()['assigned_team_id'] == team
    removed = api(auth, 'admin', 'PATCH', f"/incidents/{doc['id']}/assign", json={'team_id': None})
    assert removed.status_code == 200 and removed.json()['assigned_team_id'] is None
    assert api(auth, 'rescue', 'GET', f"/incidents/{doc['id']}").status_code == 404
    with MongoClient(CONF['MONGO_URL']) as client:
        saved = client[CONF['DB_NAME']].incidents.find_one({'id': doc['id']})
        assert saved['reporter_id'] == auth['citizen']['uid'] and saved['status'] == 'verified' and saved['assigned_team_id'] is None


def test_role_update_disposable_user(auth):
    uid = 'TEST_' + uuid.uuid4().hex
    with MongoClient(CONF['MONGO_URL']) as client:
        db = client[CONF['DB_NAME']]
        db.users.insert_one({'user_id': uid, 'name': 'TEST_Readiness User', 'email': 'TEST_readiness@example.invalid', 'role': 'citizen', 'env': 'preview'})
        try:
            denied = api(auth, 'citizen', 'PATCH', f'/users/{uid}/role', json={'role': 'administrator'})
            assert denied.status_code == 403
            for role in ['rescue', 'citizen']:
                r = api(auth, 'admin', 'PATCH', f'/users/{uid}/role', json={'role': role})
                assert r.status_code == 200 and r.json()['role'] == role
                saved = db.users.find_one({'user_id': uid})
                assert saved['role'] == role
                assert bool(saved.get('team_id')) == (role == 'rescue')
        finally:
            db.users.delete_one({'user_id': uid})


def test_truncated_png_is_rejected(auth, records):
    r = api(auth, 'citizen', 'POST', '/incidents', data=payload(), files={'photo': ('TEST_truncated.png', b'\x89PNG\r\n\x1a\nnot an image', 'image/png')})
    if r.status_code == 201:
        records['incidents'].append(r.json()['id'])
        records['files'].append(r.json()['photo_id'])
    assert r.status_code == 422, f'Truncated PNG accepted with status {r.status_code}'


def test_blank_risk_location_is_rejected(auth, records):
    r = api(auth, 'admin', 'POST', '/risk/assessments', json={'location': '   ', 'latitude': 18.52, 'longitude': 73.85, 'rainfall_mm': 0, 'weather_condition': 'clear', 'terrain_risk': 0, 'drainage_saturation': 0, 'historical_incidents': 0})
    if r.status_code == 201:
        records['risk_assessments'].append(r.json()['id'])
    assert r.status_code == 422, f'Blank risk location accepted with status {r.status_code}'


def test_rescue_forbidden_status(auth, records):
    r = api(auth, 'citizen', 'POST', '/incidents', data=payload())
    assert r.status_code == 201
    rid = r.json()['id']
    records['incidents'].append(rid)
    r = api(auth, 'rescue', 'PATCH', f'/incidents/{rid}/status', json={'status': 'verified'})
    assert r.status_code == 403 and 'cannot set' in r.json()['detail']