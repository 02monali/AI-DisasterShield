"""Prepare only disposable user and assign this run's TEST_ incident; inspect own AI messages."""
import json
import sys
import uuid
from pathlib import Path
from pymongo import MongoClient
sys.path.insert(0,'/app/backend/tests')
from test_disastershield_regression import CONF, api

auth=json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
uid='TEST_'+uuid.uuid4().hex
rid=json.loads(Path('/app/test_reports/iteration3_ui.json').read_text())['created']['incidents'][0]
response=api(auth,'admin','PATCH',f'/incidents/{rid}/assign',json={'team_id':'TEAM-01'})
assert response.status_code==200
with MongoClient(CONF['MONGO_URL']) as client:
    db=client[CONF['DB_NAME']]
    db.users.insert_one({'user_id':uid,'name':'TEST_Iteration3 Disposable','email':'TEST_iteration3@example.invalid','role':'citizen','env':'preview'})
    messages=list(db.chat_messages.find({'user_id':auth['citizen']['uid'],'content':{'$regex':'^TEST_Iteration3'}},{'_id':0}))
    print(json.dumps({'created_user':uid,'own_ai_messages':messages},ensure_ascii=False))
Path('/app/test_reports/iteration3_created_user.json').write_text(json.dumps({'user_id':uid}))