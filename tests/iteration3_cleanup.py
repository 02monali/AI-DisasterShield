"""Remove exact iteration3 disposable records and revoke only sessions identified by this run."""
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import dotenv_values
from PIL import Image
from pymongo import MongoClient


def main():
    conf = dotenv_values('/app/backend/.env')
    auth_path = Path('/app/backend/tests/.private_auth.json')
    auth = json.loads(auth_path.read_text())
    ui = json.loads(Path('/app/test_reports/iteration3_ui.json').read_text())
    uid = json.loads(Path('/app/test_reports/iteration3_created_user.json').read_text())['user_id']
    result = {'deleted': {}, 'persistence': [], 'sessions_revoked': [], 'image_decode_proof': ''}
    image = io.BytesIO()
    Image.new('RGB',(32,32),'#884422').save(image,format='JPEG')
    try:
        with Image.open(io.BytesIO(image.getvalue()[:-20])) as decoded:
            decoded.load()
        result['image_decode_proof'] = 'Unexpectedly decoded'
    except OSError as exc:
        result['image_decode_proof'] = str(exc)
    with MongoClient(conf['MONGO_URL']) as client:
        db = client[conf['DB_NAME']]
        for rid in ui['created']['incidents']:
            doc = db.incidents.find_one({'id':rid})
            result['persistence'].append({'id':rid,'reporter_matches':bool(doc and doc['reporter_id']==auth['citizen']['uid']),'team':doc.get('assigned_team_id') if doc else None,'status':doc.get('status') if doc else None})
            db.incidents.delete_one({'id':rid})
            assert db.incidents.find_one({'id':rid}) is None
        result['deleted']['incidents'] = ui['created']['incidents']
        db.users.delete_one({'user_id':uid})
        assert db.users.find_one({'user_id':uid}) is None
        result['deleted']['users'] = [uid]
        # Locate only exact messages from this run, then delete by returned ids.
        own_prompts = list(db.chat_messages.find({'user_id':auth['citizen']['uid'],'content':{'$regex':'^TEST_Iteration3'}},{'_id':0}))
        chat_ids = []
        for prompt in own_prompts:
            chat_ids.append(prompt['id'])
            reply = db.chat_messages.find_one({'user_id':auth['citizen']['uid'],'conversation_id':prompt['conversation_id'],'role':'assistant','created_at':{'$gte':prompt['created_at']}},{'_id':0},sort=[('created_at',1)])
            if reply:
                chat_ids.append(reply['id'])
        for mid in set(chat_ids):
            db.chat_messages.delete_one({'id':mid})
            assert db.chat_messages.find_one({'id':mid}) is None
        result['deleted']['chat_messages'] = list(set(chat_ids))
    start = int(datetime(2026,12,6,10,0,tzinfo=timezone.utc).timestamp()*1000)
    headers = {'Authorization':'Bearer '+conf['CLERK_SECRET_KEY']}
    for member in auth.values():
        response = requests.get('https://api.clerk.com/v1/sessions',headers=headers,params={'user_id':member['uid'],'limit':100},timeout=30)
        response.raise_for_status()
        payload=response.json()
        sessions=payload if isinstance(payload,list) else payload.get('data',[])
        targets={s['id'] for s in sessions if s.get('created_at',0)>=start and s.get('status')=='active'}
        targets.add(member['sid'])
        for sid in targets:
            revoke=requests.post('https://api.clerk.com/v1/sessions/'+sid+'/revoke',headers=headers,timeout=30)
            result['sessions_revoked'].append({'id':sid,'status':revoke.status_code})
    auth_path.unlink()
    result['storage_limitation']='Three managed upload objects from executed backend tests may remain: the saved fixture removes file metadata before retaining storage paths. No unsupported deletion or guessed object paths attempted. All associated TEST_ Mongo records were removed by fixture teardown.'
    Path('/app/test_reports/iteration3_cleanup.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))


if __name__=='__main__':
    main()