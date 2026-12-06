"""Regression coverage: webhook concurrency, paginated retention, assignment metadata, manual deletion races."""
import asyncio
import io
import json
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
import requests
from PIL import Image
from pymongo import MongoClient

sys.path.insert(0, '/app/tests')
import iteration7_support as support

reg = support.regression


@pytest.fixture
def preview_auth():
    if not support.AUTH.exists():
        pytest.skip('Prepare documented preview sessions using iteration7_support.py setup')
    return json.loads(support.AUTH.read_text())


def track(incident):
    manifest = json.loads(support.MANIFEST.read_text())
    manifest['incidents'].append(incident['id'])
    if incident.get('photo_id'):
        manifest['files'].append(incident['photo_id'])
    support.MANIFEST.write_text(json.dumps(manifest))


def test_assignment_reopens_without_stale_metadata(preview_auth):
    auth = preview_auth
    r = reg.api(auth, 'citizen', 'POST', '/incidents', data={'disaster_type':'Other','description':'TEST_Iteration7 assignment timestamp regression','location_name':'TEST_Metadata','latitude':18.52,'longitude':73.85,'severity':'Low'})
    assert r.status_code == 201, r.text
    doc = r.json()
    track(doc)
    team = reg.api(auth, 'rescue', 'GET', '/dashboard/rescue').json()['team']['id']
    for team_id, expected in [(team, 'dispatching'), (None, 'verified')]:
        resolved = reg.api(auth, 'admin', 'PATCH', f"/incidents/{doc['id']}/status", json={'status':'resolved'})
        assert resolved.status_code == 200 and resolved.json()['resolved_at']
        persisted = reg.api(auth, 'admin', 'GET', f"/incidents/{doc['id']}")
        assert persisted.json()['resolved_at'] == resolved.json()['resolved_at']
        r = reg.api(auth, 'admin', 'PATCH', f"/incidents/{doc['id']}/assign", json={'team_id':team_id})
        assert r.status_code == 200 and r.json()['status'] == expected
        saved = reg.api(auth, 'citizen', 'GET', f"/incidents/{doc['id']}")
        assert saved.status_code == 200 and saved.json()['status'] == expected
        assert saved.json()['assigned_team_id'] == team_id and 'resolved_at' not in saved.json()


def test_concurrent_administrator_deletion(preview_auth):
    auth = preview_auth
    output = io.BytesIO()
    Image.new('RGB', (8, 8), '#11aaff').save(output, format='PNG')
    r = reg.api(auth, 'citizen', 'POST', '/incidents', data={'disaster_type':'Flood','description':'TEST_Iteration7 citizen rescue deleted evidence','location_name':'TEST_Deleted evidence','latitude':18.52,'longitude':73.85,'severity':'Low'}, files={'photo':('TEST_iteration7.png',output.getvalue(),'image/png')})
    assert r.status_code == 201, r.text
    doc = r.json()
    track(doc)
    fid = doc['photo_id']
    for role in ['citizen', 'rescue']:
        forbidden = reg.api(auth, role, 'DELETE', f'/files/{fid}')
        assert forbidden.status_code == 403 and 'not permitted' in forbidden.json()['detail']
    team = reg.api(auth, 'rescue', 'GET', '/dashboard/rescue').json()['team']['id']
    assert reg.api(auth, 'admin', 'PATCH', f"/incidents/{doc['id']}/assign", json={'team_id':team}).status_code == 200
    for role in ['citizen', 'rescue', 'admin']:
        read = reg.api(auth, role, 'GET', f'/files/{fid}/download')
        assert read.status_code == 200 and read.content == output.getvalue()
    token = auth['admin']['token']
    import threading
    barrier = threading.Barrier(8)
    def delete(_):
        barrier.wait(timeout=20)
        return requests.delete(reg.BASE_URL + f'/api/files/{fid}', headers={'Authorization':'Bearer '+token}, timeout=60)
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(delete, range(8)))
    assert [r.status_code for r in responses] == [200]*8, [r.status_code for r in responses]
    values = [r.json() for r in responses]
    assert sum(v['status'] == 'deleted' for v in values) == 1
    assert sum(v['status'] == 'already_deleted' for v in values) == 7
    assert len({v['deleted_at'] for v in values}) == 1
    with MongoClient(reg.CONF['MONGO_URL']) as client:
        db = client[reg.CONF['DB_NAME']]
        stored = db.files.find_one({'id':fid}, {'_id':0})
        assert stored['deleted_at'] == values[0]['deleted_at']
        assert stored['deletion_reason'] == 'administrator_manual_deletion'
        assert db.audit_logs.count_documents({'resource_id':fid,'action':'evidence.access_revoked'}) == 1
        assert db.incidents.find_one({'id':doc['id']})['evidence_deleted_at'] == stored['deleted_at']
        from pathlib import Path
        Path('/app/test_reports/iteration7_storage_objects.json').write_text(json.dumps([stored],indent=2))
    for role in ['admin', 'citizen', 'rescue']:
        denied = reg.api(auth, role, 'GET', f'/files/{fid}/download')
        assert denied.status_code == 404 and denied.json()['detail'] == 'File not found'
    duplicate = reg.api(auth, 'admin', 'DELETE', f'/files/{fid}')
    assert duplicate.status_code == 200 and duplicate.json()['deleted_at'] == values[0]['deleted_at']


def test_eight_concurrent_webhooks_and_retention_pagination(monkeypatch):
    # Real ASGI route and real MongoDB, isolated to avoid deleting unrelated user evidence.
    import os

    from httpx import ASGITransport, AsyncClient
    from motor.motor_asyncio import AsyncIOMotorClient

    from backend import server
    async def verify():
        client = AsyncIOMotorClient(reg.CONF['MONGO_URL'])
        db = client['TEST_retention7_' + uuid.uuid4().hex]
        monkeypatch.setattr(server, 'db', db)
        actual_process = server.process_evidence_retention
        passes = []
        async def observe(run_id):
            passes.append(run_id)
            await actual_process(run_id)
        monkeypatch.setattr(server, 'process_evidence_retention', observe)
        ids = [f'TEST_{i:04}' for i in range(512)]
        file_ids = ids[251:]
        runs = ['TEST_parallel', 'TEST_repeat']
        old = (datetime.now(UTC)-timedelta(days=91)).isoformat()
        recent = (datetime.now(UTC)-timedelta(days=89)).isoformat()
        try:
            await db.cron_runs.create_index('run_id', unique=True)
            await db.incidents.insert_many([{'id':rid,'photo_id':rid,'status':'resolved','resolved_at':recent if i == 511 else old} for i,rid in enumerate(ids)])
            await db.files.insert_many([{'id':fid,'is_deleted':False} for fid in file_ids])
            body = {'event':'schedule.triggered','schedule_id':'evidence-retention','run_id':'TEST_body','dispatch_time':datetime.now(UTC).isoformat()}
            headers = {'Authorization':'Bearer '+os.environ['WEBHOOK_CRON_SECRET'],'X-Webhook-Id':runs[0]}
            async with AsyncClient(transport=ASGITransport(app=server.app,raise_app_exceptions=False), base_url=reg.BASE_URL) as http:
                for invalid in [{}, {'Authorization':'Bearer invalid'}]:
                    denied = await http.post('/api/cron/evidence-retention', json=body, headers=invalid)
                    assert denied.status_code == 401 and denied.json()['detail'] == 'Unauthorized'
                responses = await asyncio.gather(*[http.post('/api/cron/evidence-retention',json=body,headers=headers) for _ in range(8)])
                assert [r.status_code for r in responses] == [202]*8, [r.status_code for r in responses]
                assert sum(r.json() == {'accepted':True,'duplicate':False} for r in responses) == 1
                assert sum(r.json() == {'accepted':True,'duplicate':True} for r in responses) == 7
                assert passes == [runs[0]] and await db.cron_runs.count_documents({'run_id':runs[0]}) == 1
                completed = await db.cron_runs.find_one({'run_id':runs[0]})
                assert completed['status'] == 'completed' and completed['deleted_count'] == 260 and completed['failed_count'] == 251
                assert await db.files.count_documents({'id':{'$in':file_ids},'is_deleted':True}) == 260
                assert await db.audit_logs.count_documents({'resource_id':{'$in':ids},'action':'evidence.access_revoked'}) == 260
                assert await db.incidents.count_documents({'id':{'$in':ids[:251]},'evidence_deletion_reason':'retention_file_metadata_missing'}) == 251
                assert (await db.files.find_one({'id':ids[-1]}))['is_deleted'] is False
                second = await http.post('/api/cron/evidence-retention',json=body,headers={**headers,'X-Webhook-Id':runs[1]})
                assert second.status_code == 202 and second.json()['duplicate'] is False
                repeated = await db.cron_runs.find_one({'run_id':runs[1]})
                assert repeated['deleted_count'] == 0 and repeated['failed_count'] == 0
                assert await db.audit_logs.count_documents({'resource_id':{'$in':ids[:251]},'action':'evidence.retention_metadata_missing'}) == 251
                print('PASS 8 webhooks: one processing pass; 511 eligible across 3 pages; terminal missing metadata skipped next run')
        finally:
            for collection, key, values in [('incidents','id',ids),('files','id',file_ids),('audit_logs','resource_id',ids),('cron_runs','run_id',runs)]:
                await db[collection].delete_many({key:{'$in':values}})
                assert await db[collection].count_documents({key:{'$in':values}}) == 0
            client.close()
    asyncio.run(verify())