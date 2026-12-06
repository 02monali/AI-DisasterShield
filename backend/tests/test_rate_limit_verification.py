"""Real MongoDB throttle boundaries with isolated TEST_ identities, plus public download quota isolation."""
# ruff: noqa: F401, F811
import asyncio
import sys
import time
import uuid

import pytest
import requests
from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient
from test_disastershield_regression import BASE_URL, CONF, api, auth


def test_mongo_throttle_exact_boundaries():
    sys.path.insert(0, '/app/backend')
    from backend import server
    uid = 'TEST_' + uuid.uuid4().hex
    async def verify():
        client = AsyncIOMotorClient(CONF['MONGO_URL'])
        original = server.db
        server.db = client[CONF['DB_NAME']]
        try:
            for action, limit, window in [('incident:create',20,600),('assistant:chat',30,300),('file:download',60,60)]:
                for _ in range(limit):
                    await server.enforce_rate_limit(uid, action, limit, window)
                with pytest.raises(HTTPException) as exc:
                    await server.enforce_rate_limit(uid, action, limit, window)
                assert exc.value.status_code == 429
                assert int(exc.value.headers['Retry-After']) == window
                await server.enforce_rate_limit(uid + '_other', action, limit, window)
        finally:
            for identity in [uid, uid+'_other']:
                # Exact identifiers created by this test only.
                await server.db.rate_limits.delete_many({'user_id':identity})
            server.db = original
            client.close()
    asyncio.run(verify())


def test_public_download_throttle_and_other_user_isolation(auth):
    # Complete last: the citizen preview download bucket remains throttled until the next minute.
    initial = api(auth, 'citizen', 'GET', '/files/TEST_missing/download')
    assert initial.status_code == 404 and initial.json()['detail'] == 'File not found'
    token = auth['citizen']['token']
    with MongoClient(CONF['MONGO_URL']) as client:
        db = client[CONF['DB_NAME']]
        bucket = int(time.time()) // 60
        key = f"{auth['citizen']['uid']}:file:download:{bucket}"
        row = db.rate_limits.find_one({'id':key})
        assert row is not None
        for _ in range(60 - row['count']):
            response = requests.get(BASE_URL+'/api/files/TEST_missing/download', headers={'Authorization':'Bearer '+token}, timeout=30)
            assert response.status_code == 404 and response.json()['detail'] == 'File not found'
        assert int(time.time())//60 == bucket, 'Test crossed bucket boundary; retry once'
        response = requests.get(BASE_URL+'/api/files/TEST_missing/download', headers={'Authorization':'Bearer '+token}, timeout=30)
        assert response.status_code == 429
        assert response.headers['Retry-After'] == '60' and 'Too many requests' in response.json()['detail']
    other = api(auth, 'rescue', 'GET', '/files/TEST_missing/download')
    assert other.status_code == 404 and other.json()['detail'] == 'File not found'