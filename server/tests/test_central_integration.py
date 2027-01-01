"""Synthetic API/central-asset integration; browser interaction is tested separately."""
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from server.core import bootstrap, create_app


def test_central_multi_role_workflow_and_static_entry(tmp_path):
    dbpath=str(tmp_path/'central.sqlite3')
    app=create_app({'TESTING':True,'DATABASE':dbpath})
    passwords={r:secrets.token_urlsafe(24) for r in ['admin','manager','staff','eho']}
    con=sqlite3.connect(dbpath,isolation_level=None)
    bootstrap(con,'admin@example.test','Fictional admin',passwords['admin']);con.close()
    admin=app.test_client();manager=app.test_client();staff=app.test_client();eho=app.test_client()
    def sign_in(client,role):
        response=client.post('/api/login',json={'email':role+'@example.test','password':passwords[role]})
        assert response.status_code==200
        return {'Authorization':'Bearer '+response.json['token']}
    ah=sign_in(admin,'admin')
    for role,areas in [('manager',['deli','bistro-foh']),('staff',['deli']),('eho',['deli'])]:
        payload={'email':role+'@example.test','display_name':'Fictional '+role,'password':passwords[role],'role':role,'areas':areas}
        if role=='eho':payload['expires_at']=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(timespec='milliseconds').replace('+00:00','Z')
        assert admin.post('/api/users',headers=ah,json=payload).status_code==201
    mh,sh,eh=sign_in(manager,'manager'),sign_in(staff,'staff'),sign_in(eho,'eho')
    assert staff.get('/api/me',headers=sh).json['areas']==['deli']
    assert staff.get('/api/areas/creamery/checklists/opening',headers=sh).status_code==403
    assert manager.get('/api/areas/creamery/checklists/opening',headers=mh).status_code==403
    q={'id':'fictional-q','text':'Original fictional question','instructions':'','recurrence':'daily','active':True,'mandatory':True,'temperature':False,'note':False,'photo':False,'min':None,'max':None}
    created=manager.post('/api/areas/deli/checklists/opening',headers=mh,json={'base_version':0,'change':'First fictional version','questions':[q]})
    assert created.status_code==202
    assert manager.post('/api/areas/deli/checklist-proposals/'+created.json['id']+'/submit',headers=mh,json={}).status_code==200
    approved=admin.post('/api/areas/deli/checklist-proposals/'+created.json['id']+'/decision',headers=ah,json={'decision':'approved','note':'Independent fictional review'})
    assert approved.status_code==201
    v1=approved.json['id']
    payload={'activity':'opening','checklist_version_id':v1,'data':{'answers':{'fictional-q':{'answer':'No'}}},'corrective_action':''}
    assert staff.post('/api/areas/deli/records',headers=sh,json=payload).status_code==400
    payload['corrective_action']='Fictional correction made'
    assert staff.post('/api/areas/deli/records',headers=sh,json=payload).status_code==400
    payload['data']['exception']={'problem':'Synthetic failed opening check','affected':'Synthetic equipment','follow_up':'Manager verification','follow_up_status':'completed'}
    old=staff.post('/api/areas/deli/records',headers=sh,json=payload)
    assert old.status_code==201 and old.json['passed'] is False and old.json['submitted_at'].endswith('Z')
    q['text']='Edited fictional question';q['temperature']=True;q['min']=0;q['max']=5
    revised=manager.post('/api/areas/deli/checklists/opening',headers=mh,json={'base_version':1,'change':'Fictional edit','questions':[q]})
    assert revised.status_code==202
    assert manager.post('/api/areas/deli/checklist-proposals/'+revised.json['id']+'/submit',headers=mh,json={}).status_code==200
    revised=admin.post('/api/areas/deli/checklist-proposals/'+revised.json['id']+'/decision',headers=ah,json={'decision':'approved','note':'Independent fictional review'})
    assert revised.status_code==201 and revised.json['version']==2
    assert staff.post('/api/areas/deli/records',headers=sh,json=payload).status_code==409
    payload.update(checklist_version_id=revised.json['id'],data={'answers':{'fictional-q':{'answer':'Yes','temperature_c':3}}},corrective_action='')
    assert staff.post('/api/areas/deli/records',headers=sh,json=payload).status_code==201
    assert eho.post('/api/areas/deli/records',headers=eh,json=payload).status_code==403
    assert eho.post('/api/areas/deli/checklists/opening',headers=eh,json={}).status_code==403
    assert eho.get('/api/areas/creamery/checklists/opening',headers=eh).status_code==403
    today=datetime.now(timezone.utc).astimezone(__import__('zoneinfo').ZoneInfo('Europe/London')).date().isoformat()
    result=eho.get(f'/api/areas/deli/records?from={today}&to={today}',headers=eh)
    assert result.status_code==200 and len(result.json['records'])==2
    assert {r['checklist_version'] for r in result.json['records']}=={1,2}
    assert all(r['display_name']=='Fictional staff' for r in result.json['records'])
    assert next(r for r in result.json['records'] if r['id']==old.json['id'])['corrective_action']=='Fictional correction made'
    versions=eho.get('/api/areas/deli/checklists/opening',headers=eh).json
    assert versions[0]['questions'][0]['text']=='Edited fictional question'
    assert versions[1]['questions'][0]['text']=='Original fictional question'
    assert eho.get('/api/areas/deli/records?from=2000-01-01&to=2000-01-02',headers=eh).json['records']==[]
    page=app.test_client().get('/central')
    assert page.status_code==200 and b'/central-assets/central.js' in page.data
    assert "default-src 'self'" in page.headers['Content-Security-Policy']
    assert app.test_client().get('/central-assets/central.js').status_code==200
    assert app.test_client().get('/central-assets/schema.sql').status_code==404
