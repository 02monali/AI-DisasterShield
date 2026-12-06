"""Independent security edge cases; global retention runs only against an isolated database."""
import asyncio
import io
import json
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import requests
from PIL import Image
from pymongo import MongoClient

sys.path.insert(0, '/app/backend/tests')
sys.path.insert(0, '/app/backend')
from test_disastershield_regression import BASE_URL, CONF, api, auth, records


@pytest.mark.parametrize('fmt,ext,mime', [('PNG','png','image/png'),('JPEG','jpg','image/jpeg'),('WEBP','webp','image/webp')])
def test_malicious_filename_full_download(auth, records, fmt, ext, mime):
    output = io.BytesIO()
    Image.new('RGB', (8,8), '#aabbcc').save(output, format=fmt)
    content = output.getvalue()
    r = api(auth, 'admin', 'POST', '/incidents', data={'disaster_type':'Other','description':'TEST_Independent malicious filename verification','location_name':'TEST_Security','latitude':18.52,'longitude':73.85,'severity':'Low'}, files={'photo':('../../hostile/a.fake.exe',content,mime)})
    assert r.status_code == 201, r.text
    doc = r.json()
    records['incidents'].append(doc['id'])
    records['files'].append(doc['photo_id'])
    with MongoClient(CONF['MONGO_URL']) as c:
        path = c[CONF['DB_NAME']].files.find_one({'id':doc['photo_id']})['storage_path']
    prefix = f"ai-disastershield/uploads/{auth['admin']['uid']}/"
    assert path.startswith(prefix)
    name = path[len(prefix):]
    assert '/' not in name and name.endswith('.'+ext)
    assert str(uuid.UUID(name.rsplit('.',1)[0])) == name.rsplit('.',1)[0]
    r = api(auth,'admin','GET',f"/files/{doc['photo_id']}/download")
    assert r.status_code == 200 and r.content == content


def test_reopen_by_assignment_clears_resolved_timestamp(auth, records):
    r = api(auth,'admin','POST','/incidents',data={'disaster_type':'Other','description':'TEST_Independent resolved assignment reopening','location_name':'TEST_Security','latitude':18.52,'longitude':73.85,'severity':'Low'})
    assert r.status_code == 201
    rid = r.json()['id']
    records['incidents'].append(rid)
    resolved = api(auth,'admin','PATCH',f'/incidents/{rid}/status',json={'status':'resolved'})
    assert resolved.status_code == 200 and resolved.json()['resolved_at']
    reopened = api(auth,'admin','PATCH',f'/incidents/{rid}/assign',json={'team_id':None})
    assert reopened.status_code == 200 and reopened.json()['status'] == 'verified'
    saved = api(auth,'admin','GET',f'/incidents/{rid}').json()
    assert 'resolved_at' not in saved, 'Assignment reopens incident but retains stale resolved_at'


def test_cors_matrix():
    headers = {'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization,content-type'}
    for origin in [BASE_URL,'https://foreign.example','null']:
        r = requests.options(BASE_URL+'/api/incidents', headers={**headers,'Origin':origin},timeout=30)
        if origin == BASE_URL:
            assert r.status_code == 200 and r.headers['access-control-allow-origin'] == BASE_URL
            assert r.headers['access-control-allow-credentials'] == 'true'
            assert 'PUT' not in r.headers['access-control-allow-methods']
        else:
            assert 'access-control-allow-origin' not in r.headers
    r = requests.options(BASE_URL+'/api/incidents',headers={**headers,'Origin':BASE_URL,'Access-Control-Request-Headers':'x-attacker'},timeout=30)
    assert r.status_code == 400 and 'Disallowed' in r.text


def test_health_database_failure_is_503(monkeypatch):
    from backend import server
    monkeypatch.setattr(server, 'db', AsyncMock())
    server.db.command.side_effect = RuntimeError('TEST_failure')
    with pytest.raises(Exception) as exc:
        asyncio.run(server.health())
    assert exc.value.status_code == 503


def test_retention_and_cron_isolated(monkeypatch):
    from backend import server
    from motor.motor_asyncio import AsyncIOMotorClient
    from httpx import ASGITransport, AsyncClient
    isolated = 'TEST_security_' + uuid.uuid4().hex
    async def verify():
        client = AsyncIOMotorClient(CONF['MONGO_URL'])
        database = client[isolated]
        monkeypatch.setattr(server,'db',database)
        ids = ['TEST_91','TEST_89']
        try:
            for fid, days in zip(ids,[91,89]):
                await database.files.insert_one({'id':fid,'is_deleted':False})
                await database.incidents.insert_one({'id':fid,'photo_id':fid,'status':'resolved','resolved_at':(datetime.now(UTC)-timedelta(days=days)).isoformat()})
            body = {'event':'schedule.triggered','schedule_id':'evidence-retention','run_id':'TEST_run','dispatch_time':datetime.now(UTC).isoformat()}
            async with AsyncClient(transport=ASGITransport(app=server.app),base_url=BASE_URL) as http:
                for headers in [{},{'Authorization':'Bearer wrong'}]:
                    r = await http.post('/api/cron/evidence-retention',json=body,headers=headers)
                    assert r.status_code == 401 and r.json()['detail'] == 'Unauthorized'
                headers = {'Authorization':'Bearer '+os.environ['WEBHOOK_CRON_SECRET'],'X-Webhook-Id':'TEST_exact'}
                r = await http.post('/api/cron/evidence-retention',json=body,headers=headers)
                assert r.status_code == 202 and r.json() == {'accepted':True,'duplicate':False}
                r = await http.post('/api/cron/evidence-retention',json=body,headers=headers)
                assert r.status_code == 202 and r.json()['duplicate'] is True
            old = await database.files.find_one({'id':ids[0]})
            recent = await database.files.find_one({'id':ids[1]})
            assert old['is_deleted'] is True and old['storage_object_retained'] is True
            assert recent['is_deleted'] is False
            assert await database.audit_logs.count_documents({'resource_id':ids[0]}) == 1
            assert (await database.cron_runs.find_one({'run_id':'TEST_exact'}))['status'] == 'completed'
        finally:
            for fid in ids:
                await database.files.delete_one({'id':fid})
                await database.incidents.delete_one({'id':fid})
                await database.audit_logs.delete_many({'resource_id':fid})
            await database.cron_runs.delete_one({'run_id':'TEST_exact'})
            client.close()
    asyncio.run(verify())


def test_deletion_full_role_matrix_and_metadata(auth, records):
    output = io.BytesIO()
    Image.new('RGB',(8,8)).save(output,format='PNG')
    r = api(auth,'admin','POST','/incidents',data={'disaster_type':'Other','description':'TEST_Independent delete matrix','location_name':'TEST_Security','latitude':18.52,'longitude':73.85,'severity':'Low'},files={'photo':('TEST_delete.png',output.getvalue(),'image/png')})
    assert r.status_code == 201
    doc = r.json()
    fid, rid = doc['photo_id'], doc['id']
    records['files'].append(fid)
    records['incidents'].append(rid)
    for role in ['citizen','rescue']:
        r = api(auth,role,'DELETE',f'/files/{fid}')
        assert r.status_code == 403 and 'not permitted' in r.json()['detail']
    for expected in ['deleted','already_deleted']:
        r = api(auth,'admin','DELETE',f'/files/{fid}')
        assert r.status_code == 200 and r.json()['status'] == expected
    for role in ['admin','citizen','rescue']:
        r = api(auth,role,'GET',f'/files/{fid}/download')
        assert r.status_code == 404 and r.json()['detail'] == 'File not found'
    with MongoClient(CONF['MONGO_URL']) as c:
        db = c[CONF['DB_NAME']]
        saved = db.files.find_one({'id':fid})
        assert saved['is_deleted'] and saved['deleted_at'] and saved['deleted_by'] == auth['admin']['uid']
        assert saved['deletion_reason'] == 'administrator_manual_deletion' and saved['storage_object_retained'] is True
        assert db.incidents.find_one({'id':rid})['evidence_deleted_at'] == saved['deleted_at']
        assert db.audit_logs.count_documents({'resource_id':fid}) == 1
        db.audit_logs.delete_many({'resource_id':fid})


def test_clerk_permitted_and_missing_party(monkeypatch):
    import time
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from backend import clerk_auth
    monkeypatch.setenv('CLERK_PUBLISHABLE_KEY',CONF['CLERK_PUBLISHABLE_KEY'])
    monkeypatch.setenv('CORS_ORIGINS',BASE_URL)
    clerk_auth._expected_issuer.cache_clear()
    clerk_auth._authorized_parties.cache_clear()
    key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
    class SigningKey:
        def get_signing_key_from_jwt(self, _token):
            class Public:
                pass
            public = Public()
            public.key = key.public_key()
            return public
    monkeypatch.setattr(clerk_auth,'_jwks_client',lambda _:SigningKey())
    claims = {'iss':clerk_auth._expected_issuer(),'sub':'TEST_auth','sid':'TEST_session','iat':int(time.time()),'exp':int(time.time())+120}
    for extra in [{},{'azp':BASE_URL}]:
        token = jwt.encode({**claims,**extra},key,algorithm='RS256')
        assert clerk_auth.verify_session_token(token)['sub'] == 'TEST_auth'


def test_schedule_contract():
    import yaml
    cron = yaml.safe_load(Path('/app/.emergent/crons.yml').read_text())['crons'][0]
    assert cron['name'] == 'evidence-retention'
    assert cron['cron'] == '15 2 * * *' and cron['timezone'] == 'Asia/Kolkata'
    assert cron['endpoint'] == '{{BASE_URL}}/api/cron/evidence-retention'
    assert cron['method'] == 'POST' and cron['enabled'] is True


def test_concurrent_cron_duplicate_is_idempotent(monkeypatch):
    from backend import server
    from motor.motor_asyncio import AsyncIOMotorClient
    from httpx import ASGITransport, AsyncClient
    async def verify():
        client = AsyncIOMotorClient(CONF['MONGO_URL'])
        database = client['TEST_cron_race_'+uuid.uuid4().hex]
        monkeypatch.setattr(server,'db',database)
        try:
            await database.cron_runs.create_index('run_id',unique=True)
            body = {'event':'schedule.triggered','schedule_id':'evidence-retention','run_id':'TEST_race','dispatch_time':datetime.now(UTC).isoformat()}
            headers = {'Authorization':'Bearer '+os.environ['WEBHOOK_CRON_SECRET'],'X-Webhook-Id':'TEST_race'}
            async with AsyncClient(transport=ASGITransport(app=server.app,raise_app_exceptions=False),base_url=BASE_URL) as http:
                responses = await asyncio.gather(*[http.post('/api/cron/evidence-retention',json=body,headers=headers) for _ in range(4)])
            assert all(r.status_code == 202 for r in responses), [r.status_code for r in responses]
            assert sum(not r.json()['duplicate'] for r in responses) == 1
        finally:
            await database.cron_runs.delete_one({'run_id':'TEST_race'})
            client.close()
    asyncio.run(verify())