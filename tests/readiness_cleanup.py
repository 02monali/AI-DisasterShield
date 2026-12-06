"""Inspect and remove only exact records created by this readiness UI run."""
import json
import os
from pathlib import Path
import requests
from dotenv import dotenv_values
from pymongo import MongoClient


def main():
    conf=dotenv_values('/app/backend/.env')
    ui=json.loads(Path('/app/test_reports/readiness_ui.json').read_text())
    follow=json.loads(Path('/app/test_reports/readiness_followup.json').read_text())
    result={'persistence':[],'deleted':{},'objects':[]}
    with MongoClient(conf['MONGO_URL']) as client:
        db=client[conf['DB_NAME']]
        files=[]
        ids={'incidents':[d['id'] for d in ui['created']], 'risk_assessments':follow['created']['risk_assessments'], 'chat_messages':follow['created']['chat_messages'], 'files':[]}
        for doc in ui['created']:
            saved=db.incidents.find_one({'id':doc['id']})
            record=db.files.find_one({'id':doc['photo_id']}) if doc.get('photo_id') else None
            result['persistence'].append({'id':doc['id'],'status':saved.get('status') if saved else None,'reporter_matches':bool(saved and saved['reporter_id']==doc['reporter_id']),'team':saved.get('assigned_team_id') if saved else None,'photo_owner_matches':bool(record and record['owner_id']==doc['reporter_id']),'storage_reference_present':bool(record and record['storage_path'])})
            if record:
                files.append(record)
                ids['files'].append(record['id'])
        if files:
            base=(conf.get('INTEGRATION_PROXY_URL') or os.environ.get('INTEGRATION_PROXY_URL') or 'https://integrations.emergentagent.com').rstrip('/')+'/objstore/api/v1/storage'
            r=requests.post(base+'/init',json={'emergent_key':conf.get('EMERGENT_LLM_KEY') or os.environ['EMERGENT_LLM_KEY']},timeout=30)
            r.raise_for_status()
            key=r.json()['storage_key']
            for record in files:
                deleted=requests.delete(base+'/objects/'+record['storage_path'],headers={'X-Storage-Key':key},timeout=30)
                result['objects'].append({'file_id':record['id'],'delete_status':deleted.status_code})
        for collection, values in ids.items():
            result['deleted'][collection]=[]
            for rid in values:
                db[collection].delete_one({'id':rid})
                assert db[collection].find_one({'id':rid}) is None
                result['deleted'][collection].append(rid)
    private=Path('/app/backend/tests/.private_auth.json')
    if private.exists():
        auth=json.loads(private.read_text())
        for value in auth.values():
            r=requests.post('https://api.clerk.com/v1/sessions/'+value['sid']+'/revoke',headers={'Authorization':'Bearer '+conf['CLERK_SECRET_KEY']},timeout=30)
            assert r.status_code==200
        private.unlink()
    result['limitation']='The existing backend regression fixture deleted file metadata without retaining object paths; its three uploads may remain in managed storage. No unknown paths were guessed or deleted.'
    Path('/app/test_reports/readiness_cleanup.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))


if __name__=='__main__':
    main()