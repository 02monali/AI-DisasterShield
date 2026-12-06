"""Remove only this regression run's exact recorded IDs; never reset demo or account data."""
import json
import os
from pathlib import Path
from dotenv import dotenv_values
from pymongo import MongoClient
import requests


def main():
    conf=dotenv_values('/app/backend/.env')
    client=MongoClient(conf['MONGO_URL'])
    db=client[conf['DB_NAME']]
    known=json.loads(Path('/app/test_reports/ui_results.json').read_text())['created']
    # Recover IDs from the earlier timed-out run using the complete unique payload we submitted.
    reports=list(db.incidents.find({'description':'TEST_UI regression damaged drainage near roadway, no immediate danger.','location_name':'TEST_UI Pune Independent Regression'},{'_id':0}))
    risks=list(db.risk_assessments.find({'location':'TEST_UI Regression Risk'},{'_id':0}))
    prompts=['TEST_UI Give two brief flood safety precautions.','TEST_UI_FOLLOWUP पुरापासून सुरक्षित राहण्यासाठी दोन छोटी वाक्ये सांगा.','TEST_UI_FINAL पुरापासून सुरक्षित राहण्यासाठी दोन छोटी वाक्ये सांगा.']
    query={'role':'user','content':{'$in':prompts}}
    chats=list(db.chat_messages.find(query,{'_id':0}))
    chat_ids=[]
    for chat in chats:
        chat_ids.extend(m['id'] for m in db.chat_messages.find({'user_id':chat['user_id'],'conversation_id':chat['conversation_id']},{'_id':0,'id':1}))
    files=[]
    for report in reports:
        if report.get('photo_id'):
            f=db.files.find_one({'id':report['photo_id']},{'_id':0})
            if f:
                files.append(f)
    cleanup={'incidents':list(set(known['incidents']+[d['id'] for d in reports])),'risk_assessments':list(set(known['risk_assessments']+[d['id'] for d in risks])),'files':[f['id'] for f in files],'chat_messages':list(set(chat_ids))}
    for collection,ids in cleanup.items():
        for rid in ids:
            db[collection].delete_one({'id':rid})
    # Delete only object paths obtained from the exact file records belonging to our created reports.
    storage_results=[]
    if files:
        base=(conf.get('INTEGRATION_PROXY_URL') or 'https://integrations.emergentagent.com').rstrip('/')+'/objstore/api/v1/storage'
        init=requests.post(base+'/init',json={'emergent_key':conf.get('EMERGENT_LLM_KEY') or os.environ['EMERGENT_LLM_KEY']},timeout=30)
        init.raise_for_status()
        for f in files:
            r=requests.delete(base+'/objects/'+f['storage_path'],headers={'X-Storage-Key':init.json()['storage_key']},timeout=30)
            storage_results.append({'file_id':f['id'],'status':r.status_code})
    summary={'deleted_ids':cleanup,'managed_object_deletions':storage_results,'note':'Only exact TEST_ payloads created by this run were recovered; seeded incidents, users, roles and passwords untouched. Database test records were removed. Managed object cleanup is unverified: earlier pytest metadata was already removed; first UI cleanup removed metadata before encountering missing local EMERGENT_LLM_KEY. Never guess object paths.'}
    Path('/app/test_reports/cleanup_results.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary))
    private=Path('/app/backend/tests/.private_auth.json')
    if private.exists():
        auth=json.loads(private.read_text())
        for value in auth.values():
            requests.post('https://api.clerk.com/v1/sessions/'+value['sid']+'/revoke',headers={'Authorization':'Bearer '+conf['CLERK_SECRET_KEY']},timeout=30)
        private.unlink()
    client.close()


if __name__=='__main__':
    main()