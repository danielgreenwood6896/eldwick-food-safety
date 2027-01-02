import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
from server.core import bootstrap, create_app

SITES=['bistro-foh','bistro-boh','deli','creamery']
def password(): return secrets.token_urlsafe(24)
def future(): return (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(timespec='milliseconds').replace('+00:00','Z')
def headers(value): return {'Authorization':'Bearer '+value}
def question(text='Synthetic check'):
    return {'id':'q1','text':text,'instructions':'Fictional','active':True,'mandatory':True,'recurrence':'daily','temperature':True,'note':True,'photo':False,'min':0,'max':5}

@pytest.fixture
def ctx(tmp_path):
    path=str(tmp_path/'test.sqlite3'); app=create_app({'TESTING':True,'DATABASE':path,'ALLOWED_ORIGINS':'https://example.test'})
    conn=sqlite3.connect(path,isolation_level=None); bootstrap(conn,'admin@example.test','Synthetic admin',password_value:=password()); conn.close()
    c=app.test_client(); login=c.post('/api/login',json={'email':'admin@example.test','password':password_value}); assert login.status_code==200
    admin=login.json['token']; users={}; passwords={}
    for role,areas in [('manager',['bistro-foh','deli']),('staff',['bistro-foh']),('eho',['bistro-foh'])]:
        pw=password(); data={'email':role+'@example.test','display_name':'Synthetic '+role,'role':role,'password':pw,'areas':areas}
        if role=='eho': data['expires_at']=future()
        r=c.post('/api/users',headers=headers(admin),json=data); assert r.status_code==201, r.json
        users[role]=r.json['id']; passwords[role]=pw
    tokens={}
    for role in users:
        r=c.post('/api/login',json={'email':role+'@example.test','password':passwords[role]}); assert r.status_code==200
        tokens[role]=r.json['token']
    pw2=password();r=c.post('/api/users',headers=headers(admin),json={'email':'admin2@example.test','display_name':'Synthetic second owner','role':'admin','password':pw2,'areas':[]});assert r.status_code==201
    second=c.post('/api/login',json={'email':'admin2@example.test','password':pw2}).json['token']
    return {'app':app,'client':c,'path':path,'admin':admin,'second_admin':second,'users':users,'tokens':tokens,'passwords':passwords,'admin_password':password_value}

def approve_draft(c,area,ident,proposer,approver,decision='approved'):
    p=f'/api/areas/{area}/checklist-proposals/{ident}'
    assert c.post(p+'/submit',headers=headers(proposer),json={}).status_code==200
    r=c.post(p+'/decision',headers=headers(approver),json={'decision':decision,'note':'Synthetic independent review'});assert r.status_code==201, r.json
    return r.json

def create_equipment(c,area,proposer,approver,data):
    r=c.post(f'/api/areas/{area}/equipment',headers=headers(proposer),json={**data,'change_reason':'Synthetic initial limit'});assert r.status_code==201, r.json
    if r.json['proposal_id']:approve_draft(c,area,r.json['proposal_id'],proposer,approver)
    return r

def create_checklist(c,token,approver,area='bistro-foh',text='First'):
    r=c.post(f'/api/areas/{area}/checklists/opening',headers=headers(token),json={'base_version':0,'change':'Initial test','questions':[question(text)]}); assert r.status_code==202
    return approve_draft(c,area,r.json['id'],token,approver)

def test_auth_restrictions_and_cross_site(ctx):
    c=ctx['client']; a=ctx['admin']; t=ctx['tokens']
    assert c.post('/api/login',json={'email':'staff@example.test','password':password()}).status_code==401
    assert c.get('/api/me').status_code==401
    for site in SITES: assert c.get(f'/api/areas/{site}/equipment',headers=headers(a)).status_code==200
    assert c.get('/api/areas/bistro-foh/equipment',headers=headers(t['staff'])).status_code==200
    for role in ('manager','staff','eho'):
        assert c.get('/api/areas/creamery/equipment',headers=headers(t[role])).status_code==403
    assert c.get('/api/areas/deli/equipment',headers=headers(t['manager'])).status_code==200
    assert c.post('/api/users',headers=headers(t['manager']),json={'email':'x@example.test','display_name':'X','role':'admin','areas':[],'password':password()}).status_code==403
    assert c.post('/api/users',headers=headers(a),json={'email':'x@example.test','display_name':'X','role':[],'areas':[],'password':password()}).status_code==400
    # An EHO must have a time-limited account and cannot mutate any endpoint.
    assert c.post('/api/users',headers=headers(a),json={'email':'x@example.test','display_name':'X','role':'eho','areas':['deli'],'password':password()}).status_code==400
    for endpoint,payload in [('/api/areas/bistro-foh/equipment',{'name':'X'}),('/api/areas/bistro-foh/checklists/opening',{}),('/api/areas/bistro-foh/records',{}),('/api/areas/bistro-foh/tasks',{}),('/api/areas/bistro-foh/imports',{}),('/api/users',{})]:
        assert c.post(endpoint,headers=headers(t['eho']),json=payload).status_code==403
    r=c.get('/api/me',headers={**headers(t['staff']),'Origin':'https://untrusted.example'})
    assert 'Access-Control-Allow-Origin' not in r.headers
    r=c.get('/api/me',headers={**headers(t['staff']),'Origin':'https://example.test'})
    assert r.headers['Access-Control-Allow-Origin']=='https://example.test'

def test_isolated_demo_mode_read_only_and_revocation(ctx):
    c=ctx['client']; admin=ctx['admin']; app=ctx['app']
    identities={}
    for name in ('Marlon','Louisa'):
        pw=password()
        email=name.lower()+'-demo@example.test'
        created=c.post('/api/users',headers=headers(admin),json={
            'email':email,'display_name':name+' (demo)','role':'eho',
            'password':pw,'areas':SITES,'expires_at':future(),
        })
        assert created.status_code==201
        identities[name]={'id':created.json['id'],'email':email,'password':pw}
    assert identities['Marlon']['password']!=identities['Louisa']['password']
    app.config['DEMO_READ_ONLY']=True
    tokens={}
    for name,identity in identities.items():
        login=c.post('/api/login',json={'email':identity['email'],'password':identity['password']})
        assert login.status_code==200
        tokens[name]=login.json['token']
        assert login.json['user']['demo_read_only'] is True
        for area in SITES:
            for path in ('checklists/opening','checklists/closing','equipment','tasks/today','schedule'):
                assert c.get(f'/api/areas/{area}/{path}',headers=headers(tokens[name])).status_code==200
            assert c.get(f'/api/areas/{area}/records?from=2027-01-01&to=2027-01-31',headers=headers(tokens[name])).status_code==200
            for path in ('records','equipment','tasks','incidents','diary-signoffs','checklists/opening'):
                assert c.post(f'/api/areas/{area}/{path}',headers=headers(tokens[name]),json={}).status_code==403
        assert c.get('/api/users',headers=headers(tokens[name])).status_code==403
        assert c.get('/api/archives/synthetic/download',headers=headers(tokens[name])).status_code==404
        assert c.post('/api/reset-password',json={}).status_code==403
    assert c.get('/api/me',headers=headers(admin)).status_code==403
    assert c.post('/api/login',json={'email':'admin@example.test','password':ctx['admin_password']}).status_code==401
    limited=ctx['tokens']['eho']
    assert c.get('/api/areas/deli/weekly-reviews',headers=headers(limited)).status_code==403
    assert c.get('/api/four-weekly-reviews',headers=headers(limited)).status_code==403
    for _ in range(5):
        assert c.post('/api/login',json={'email':identities['Louisa']['email'],'password':'wrong-password'}).status_code==401
    assert c.post('/api/login',json={'email':identities['Louisa']['email'],'password':'wrong-password'}).status_code==429
    app.config['DEMO_READ_ONLY']=False
    assert c.post(f"/api/users/{identities['Marlon']['id']}/deactivate",headers=headers(admin)).status_code==204
    app.config['DEMO_READ_ONLY']=True
    assert c.get('/api/me',headers=headers(tokens['Marlon'])).status_code==401
    assert c.get('/api/me',headers=headers(tokens['Louisa'])).status_code==200

def test_reset_deactivation_and_session_revocation(ctx):
    c=ctx['client']; a=ctx['admin']; u=ctx['users']; t=ctx['tokens']
    assert c.post(f"/api/users/{u['eho']}/reset-token",headers=headers(t['manager'])).status_code==403
    r=c.post(f"/api/users/{u['staff']}/reset-token",headers=headers(t['manager'])); assert r.status_code==200
    reset=r.json['token']; new=password()
    assert c.post('/api/reset-password',json={'token':reset,'password':new}).status_code==204
    assert c.post('/api/reset-password',json={'token':reset,'password':password()}).status_code==400
    assert c.get('/api/me',headers=headers(t['staff'])).status_code==401
    assert c.post('/api/login',json={'email':'staff@example.test','password':ctx['passwords']['staff']}).status_code==401
    r=c.post('/api/login',json={'email':'staff@example.test','password':new}); assert r.status_code==200
    assert c.post(f"/api/users/{u['staff']}/deactivate",headers=headers(t['manager'])).status_code==204
    assert c.get('/api/me',headers=headers(r.json['token'])).status_code==401
    assert c.post('/api/login',json={'email':'staff@example.test','password':new}).status_code==401
    assert c.post(f"/api/users/{u['eho']}/deactivate",headers=headers(a)).status_code==204
    assert c.get('/api/me',headers=headers(t['eho'])).status_code==401

def test_checklist_version_records_corrections_and_immutability(ctx):
    c=ctx['client']; t=ctx['tokens']; a=ctx['admin']; area='bistro-foh'; p=f'/api/areas/{area}'
    v1=create_checklist(c,t['manager'],a)
    assert c.post(p+'/checklists/opening',headers=headers(t['staff']),json={}).status_code==403
    payload={'activity':'opening','checklist_version_id':v1['id'],'data':{'answers':{'q1':{'answer':'Yes','temperature_c':8,'note':'Fictional'}}}}
    assert c.post(p+'/records',headers=headers(t['staff']),json=payload).status_code==400
    payload['corrective_action']='Synthetic action'
    r=c.post(p+'/records',headers=headers(t['staff']),json=payload); assert r.status_code==201 and r.json['passed'] is False
    record=r.json['id']; stamp=r.json['submitted_at']; assert stamp.endswith('Z')
    assert c.post(p+f'/records/{record}/corrections',headers=headers(t['staff']),json={'reason':'x','correction':'x'}).status_code==403
    assert c.post(p+f'/records/{record}/corrections',headers=headers(t['eho']),json={'reason':'x','correction':'x'}).status_code==403
    assert c.post(p+f'/records/{record}/corrections',headers=headers(t['manager']),json={'reason':'Synthetic reason','correction':'Synthetic correction'}).status_code==201
    r=c.post(p+'/checklists/opening',headers=headers(t['manager']),json={'base_version':1,'change':'Edit','questions':[question('Second')]}); assert r.status_code==202
    r=approve_draft(c,area,r.json['id'],t['manager'],a);assert r['version']==2
    assert c.post(p+'/checklists/opening',headers=headers(t['manager']),json={'base_version':1,'change':'Stale','questions':[question()]}).status_code==409
    assert c.post(p+'/records',headers=headers(t['staff']),json=payload).status_code==409
    versions=c.get(p+'/checklists/opening',headers=headers(t['eho'])).json; assert versions[1]['questions'][0]['text']=='First'
    today=datetime.now().date().isoformat(); rows=c.get(p+'/records',headers=headers(t['eho']),query_string={'from':today,'to':today}).json['records']
    row=next(r for r in rows if r['id']==record); assert row['checklist_version']==1 and row['submitted_at']==stamp and row['corrections'][0]['reason']=='Synthetic reason'
    con=sqlite3.connect(ctx['path'])
    for sql in ["UPDATE records SET passed=1",'DELETE FROM records','UPDATE checklist_versions SET version=9','DELETE FROM corrections','DELETE FROM audit']:
        with pytest.raises(sqlite3.IntegrityError): con.execute(sql)
    con.close()

def test_checklist_problem_and_measurement_are_saved_in_one_record(ctx):
    c=ctx['client'];t=ctx['tokens'];a=ctx['admin'];area='bistro-foh';p=f'/api/areas/{area}'
    version=create_checklist(c,t['manager'],a)
    payload={'activity':'opening','checklist_version_id':version['id'],'data':{'answers':{'q1':{'answer':'Yes','note':'Fictional measurement'}}}}
    assert c.post(p+'/records',headers=headers(t['staff']),json=payload).status_code==400
    payload['data']['answers']['q1']['temperature_c']=8
    payload['data']['exception']={
        'problem':'Fictional reading outside the approved range.',
        'affected':'Synthetic test equipment.',
        'follow_up':'Manager recheck completed.',
        'follow_up_status':'completed',
    }
    payload['corrective_action']='Synthetic corrective action.'
    saved=c.post(p+'/records',headers=headers(t['staff']),json=payload)
    assert saved.status_code==201 and saved.json['passed'] is False
    today=datetime.fromisoformat(saved.json['submitted_at'].replace('Z','+00:00')).astimezone(ZoneInfo('Europe/London')).date().isoformat()
    rows=c.get(p+'/records',headers=headers(t['staff']),query_string={'from':today,'to':today}).json['records']
    matched=[row for row in rows if row['id']==saved.json['id']]
    assert len(matched)==1
    assert matched[0]['data']['exception']['problem']==payload['data']['exception']['problem']
    assert matched[0]['corrective_action']==payload['corrective_action']

def test_temperature_permissions_reports_and_synthetic_import(ctx):
    c=ctx['client']; a=ctx['admin']; t=ctx['tokens']; p='/api/areas/bistro-foh'
    r=create_equipment(c,'bistro-foh',t['manager'],a,{'name':'Synthetic fridge','min_c':0,'max_c':5}); assert r.status_code==201
    equip=r.json['id']; data={'activity':'temperature','data':{'equipment_id':equip,'temperature_c':9},'passed':True,'submitted_at':'1999-01-01T00:00:00Z'}
    assert c.post(p+'/records',headers=headers(t['staff']),json=data).status_code==400
    data['corrective_action']='Synthetic transfer'; r=c.post(p+'/records',headers=headers(t['staff']),json=data); assert r.status_code==201 and not r.json['passed'] and not r.json['submitted_at'].startswith('1999')
    assert c.post('/api/areas/deli/records',headers=headers(a),json=data).status_code==404
    today=datetime.now().date().isoformat(); before='2000-01-01'; q={'from':today,'to':today}
    assert len(c.get(p+'/records',headers=headers(t['eho']),query_string=q).json['records'])==1
    assert len(c.get(p+'/records',headers=headers(t['eho']),query_string={'from':before,'to':before}).json['records'])==0
    imp={'source_id':'synthetic-device:one','original_at':'2000-01-01T12:00:00Z','record':{'type':'training','author':'unknown'}}
    assert c.post(p+'/imports',headers=headers(t['staff']),json=imp).status_code==403
    assert c.post(p+'/imports',headers=headers(t['manager']),json=imp).status_code==201
    assert c.post(p+'/imports',headers=headers(t['manager']),json=imp).status_code==409
    assert c.post('/api/areas/deli/imports',headers=headers(a),json=imp).status_code==409
    old=c.get(p+'/records',headers=headers(t['eho']),query_string={'from':before,'to':before}).json['records']
    assert len(old)==1 and old[0]['author_status']=='unverified_import' and old[0]['original_at'].startswith(before)
    assert old[0]['data']=={'redacted':True} and old[0]['import_source_id'] is None
    assert len(c.get(p+'/records',headers=headers(t['eho']),query_string=q).json['records'])==1
    assert c.get('/api/areas/deli/records',headers=headers(t['eho']),query_string=q).status_code==403

def test_tasks_and_multi_client_visibility(ctx):
    c=ctx['client']; t=ctx['tokens']; p='/api/areas/bistro-foh'
    assert c.post(p+'/tasks',headers=headers(t['staff']),json={}).status_code==403
    r=c.post(p+'/tasks',headers=headers(t['manager']),json={'title':'Synthetic task','recurrence':'daily','assigned_user_id':ctx['users']['staff']}); assert r.status_code==201
    assert len(c.get(p+'/tasks',headers=headers(t['staff'])).json)==1
    other=ctx['app'].test_client(); assert len(other.get(p+'/tasks',headers=headers(t['staff'])).json)==1
    bad=c.post('/api/areas/deli/tasks',headers=headers(t['manager']),json={'title':'Test','recurrence':'daily','assigned_user_id':ctx['users']['staff']}); assert bad.status_code==400

@pytest.mark.parametrize('area',SITES)
def test_each_area_has_separate_server_records(ctx,area):
    c=ctx['client']; a=ctx['admin']; p=f'/api/areas/{area}'
    temperature_data={'temperature_c':3}
    if area=='bistro-boh':
        slots_url=p+'/temperature-slots'
        slots=c.get(slots_url,headers=headers(a)).json
        equipment_ids=[]
        for index,slot in enumerate(slots):
            extra=create_equipment(c,area,a,ctx['second_admin'],{
                'name':f'Synthetic {slot["slot_type"]} {index+1}',
                'category':slot['slot_type'],
                'max_c':5,
            })
            equipment_ids.append(extra.json['id'])
        mapped_equipment={}
        for slot,equipment_id in zip(slots,equipment_ids):
            mapped=c.post(f"{slots_url}/{slot['slot_id']}",headers=headers(a),json={
                'label':f"Synthetic {slot['slot_type']} row",
                'equipment_id':equipment_id,
                'confirmed':True,
                'reason':'Synthetic test mapping',
            })
            assert mapped.status_code==204
            mapped_equipment[slot['slot_id']]=equipment_id
        temperature_data.update({
            'equipment_id':mapped_equipment['fridge-1'],
            'reading_period':'opening',
            'reading_confirmed':True,
            'temperature_slot_id':'fridge-1',
        })
    else:
        eq=create_equipment(c,area,a,ctx['second_admin'],{'name':'Synthetic unit','max_c':5}); assert eq.status_code==201
        temperature_data['equipment_id']=eq.json['id']
    rec=c.post(p+'/records',headers=headers(a),json={'activity':'temperature','data':temperature_data}); assert rec.status_code==201
    today=datetime.now().date().isoformat(); got=c.get(p+'/records',headers=headers(a),query_string={'from':today,'to':today}).json['records']
    assert len(got)==1 and got[0]['id']==rec.json['id'] and got[0]['area_id']==area
    for other in set(SITES)-{area}:
        assert c.get(f'/api/areas/{other}/records',headers=headers(a),query_string={'from':today,'to':today}).json['records']==[]

def test_inspector_expiry_and_login_lockout(ctx):
    c=ctx['client']; t=ctx['tokens']; con=sqlite3.connect(ctx['path'])
    con.execute("UPDATE users SET expires_at='2000-01-01T00:00:00.000Z' WHERE id=?",(ctx['users']['eho'],)); con.commit(); con.close()
    assert c.get('/api/me',headers=headers(t['eho'])).status_code==401
    for _ in range(5): assert c.post('/api/login',json={'email':'none@example.test','password':password()}).status_code==401
    assert c.post('/api/login',json={'email':'none@example.test','password':password()}).status_code==429

def test_practice_demo_pin_and_private_pdf_archive(ctx):
    c=ctx['client']; app=ctx['app']; owner=ctx['admin']
    assert c.get('/api/practice-accounts').status_code==404
    app.config['PRACTICE_FIXTURE_MODE']=True
    app.config['PRACTICE_LOGIN_ALIASES']={
        'staff':{'email':'admin@example.test','password':'fictional-staff-secret'},
        'manager':{'email':'manager@example.test','password':'fictional-manager-secret'},
    }
    accounts=c.get('/api/practice-accounts')
    assert accounts.status_code==200
    assert {item['name'] for item in accounts.json}=={'Daniel','Marlon'}
    assert c.post('/api/login',json={'email':'Daniel','password':'1234'}).status_code==200
    assert c.post('/api/login',json={'email':'Marlon','password':'1234'}).status_code==200
    assert c.post('/api/login',json={'email':'Daniel','password':'9999'}).status_code==401
    app.config['PRACTICE_FIXTURE_MODE']=False

    today=datetime.now().date().isoformat()
    generated=c.post('/api/areas/deli/archives/generate',headers=headers(owner),json={
        'document_type':'daily_diary','period_start':today,'period_end':today,
    })
    assert generated.status_code==201
    ident=generated.json['id']
    metadata=c.get('/api/archives/'+ident,headers=headers(owner))
    assert metadata.status_code==200
    assert metadata.json['sha256']==generated.json['sha256']
    download=c.get('/api/archives/'+ident+'/download',headers=headers(owner))
    assert download.status_code==200 and download.data.startswith(b'%PDF-')
    correction=c.post('/api/areas/deli/archives/generate',headers=headers(owner),json={
        'document_type':'daily_diary_correction','period_start':today,'period_end':today,
        'corrected_from':ident,
    })
    assert correction.status_code==201
    assert correction.json['version']==2
    assert correction.json['id']!=ident
    corrected=c.get('/api/archives/'+correction.json['id']+'/download',headers=headers(owner))
    assert corrected.status_code==200 and corrected.data.startswith(b'%PDF-')
    assert c.get('/api/archives',headers=headers(ctx['tokens']['eho'])).status_code==200


def test_practice_username_aliases_require_explicit_fixture_mode(ctx):
    c=ctx['client']; app=ctx['app']
    staff_password=password(); manager_password=password()
    created=c.post('/api/users',headers=headers(ctx['admin']),json={
        'email':'practice-staff@example.test','display_name':'Synthetic Deli staff',
        'role':'staff','areas':['deli'],'password':staff_password,
    })
    assert created.status_code==201
    app.config['PRACTICE_LOGIN_ALIASES']={
        'staff':{'email':'practice-staff@example.test','password':password()},
        'manager':{'email':'manager@example.test','password':manager_password},
    }

    assert c.post('/api/login',json={'email':'staff','password':app.config['PRACTICE_LOGIN_ALIASES']['staff']['password']}).status_code==401
    app.config['PRACTICE_FIXTURE_MODE']=True
    staff_login=c.post('/api/login',json={'email':'staff','password':app.config['PRACTICE_LOGIN_ALIASES']['staff']['password']})
    manager_login=c.post('/api/login',json={'email':'manager','password':manager_password})
    assert staff_login.status_code==manager_login.status_code==200
    assert staff_login.json['user']['role']=='staff' and staff_login.json['user']['areas']==['deli']
    assert manager_login.json['user']['role']=='manager' and 'deli' in manager_login.json['user']['areas']
    assert c.post('/api/login',json={'email':'staff','password':password()}).status_code==401
    app.config['PRACTICE_FIXTURE_MODE']=False
    assert c.post('/api/login',json={'email':'staff','password':app.config['PRACTICE_LOGIN_ALIASES']['staff']['password']}).status_code==401
    assert c.post('/api/login',json={'email':'staff@example.test','password':ctx['passwords']['staff']}).status_code==200

def test_london_dst_date_bounds_and_staff_cannot_manage_audit(ctx):
    from server.operations import bounds
    assert bounds('2026-03-29','2026-03-29')==('2026-03-29T00:00:00.000Z','2026-03-29T23:00:00.000Z')
    assert bounds('2026-10-25','2026-10-25')==('2026-10-24T23:00:00.000Z','2026-10-26T00:00:00.000Z')
    c=ctx['client']; t=ctx['tokens']; p='/api/areas/bistro-foh/audit'
    assert c.get(p,headers=headers(t['staff'])).status_code==403
    assert c.get(p,headers=headers(t['eho'])).status_code==403
    assert c.get(p,headers=headers(t['manager'])).status_code==200

def test_independent_clients_see_server_record_and_no_edit_api(ctx):
    c=ctx['client']; other=ctx['app'].test_client(); t=ctx['tokens']; p='/api/areas/bistro-foh'
    r=c.post(p+'/records',headers=headers(t['staff']),json={'activity':'cleaning','data':{'description':'Synthetic clean','passed':True}})
    assert r.status_code==201; ident=r.json['id']; today=datetime.now().date().isoformat()
    result=other.get(p+'/records',headers=headers(t['manager']),query_string={'from':today,'to':today}); assert result.status_code==200
    record=next(row for row in result.json['records'] if row['id']==ident)
    assert record['display_name']=='Synthetic staff' and record['user_id']==ctx['users']['staff'] and record['submitted_at']==r.json['submitted_at']
    assert other.put(p+'/records/'+ident,headers=headers(t['manager']),json={'passed':False}).status_code in (404,405)
    assert other.delete(p+'/records/'+ident,headers=headers(t['manager'])).status_code in (404,405)
    assert other.get(p+'/records',headers=headers(t['eho']),query_string={'from':today,'to':today}).json['records'][0]['id']==ident
    conn=sqlite3.connect(ctx['path']); ph=conn.execute('SELECT password_hash FROM users WHERE id=?',(ctx['users']['staff'],)).fetchone()[0]
    token_hash=conn.execute('SELECT token_hash FROM sessions WHERE user_id=?',(ctx['users']['staff'],)).fetchone()[0];conn.close()
    assert ph.startswith('$argon2id$') and ctx['passwords']['staff'] not in ph and token_hash!=t['staff']

def test_manager_account_scope_and_parameterised_data(ctx):
    c=ctx['client']; t=ctx['tokens']; pw=password()
    good={'email':'new@example.test','display_name':'Synthetic new','role':'staff','areas':['deli'],'password':pw}
    assert c.post('/api/users',headers=headers(t['manager']),json=good).status_code==201
    bad={**good,'email':'outside@example.test','areas':['creamery']}
    assert c.post('/api/users',headers=headers(t['manager']),json=bad).status_code==400
    injection="test'); DROP TABLE records; --"
    p='/api/areas/bistro-foh'
    assert c.post(p+'/records',headers=headers(t['staff']),json={'activity':'cleaning','data':{'description':injection,'passed':True}}).status_code==201
    today=datetime.now().date().isoformat(); rows=c.get(p+'/records',headers=headers(t['eho']),query_string={'from':today,'to':today}).json['records']
    assert rows[0]['data']['description']==injection
    assert c.get('/api/me',headers=headers(t['staff'])).status_code==200

def test_required_photo_is_validated(ctx):
    import base64
    from io import BytesIO
    from PIL import Image
    c=ctx['client']; t=ctx['tokens']; p='/api/areas/bistro-foh'; q=question();q['photo']=True
    proposal=c.post(p+'/checklists/opening',headers=headers(t['manager']),json={'base_version':0,'change':'Synthetic photo','questions':[q]});assert proposal.status_code==202
    version=approve_draft(c,'bistro-foh',proposal.json['id'],t['manager'],ctx['admin'])
    answer={'answer':'Yes','temperature_c':3,'note':'Synthetic','photo':'data:image/png;base64,iVBORw0KGgo='}
    data={'activity':'opening','checklist_version_id':version['id'],'data':{'answers':{'q1':answer}}}
    assert c.post(p+'/records',headers=headers(t['staff']),json=data).status_code==400
    image=Image.new('RGB',(1,1),(255,255,255)); output=BytesIO();image.save(output,format='PNG')
    answer['photo']='data:image/png;base64,'+base64.b64encode(output.getvalue()).decode()
    assert c.post(p+'/records',headers=headers(t['staff']),json=data).status_code==201

def test_training_obeys_date_filters(ctx):
    c=ctx['client']; t=ctx['tokens']; p='/api/areas/bistro-foh'; today=datetime.now().date().isoformat()
    posted=c.post(p+'/records',headers=headers(t['staff']),json={'activity':'training','data':{'description':'Synthetic training evidence','passed':True}})
    assert posted.status_code==201
    current=c.get(p+'/records',headers=headers(t['eho']),query_string={'from':today,'to':today}).json['records']
    past=c.get(p+'/records',headers=headers(t['eho']),query_string={'from':'2001-01-01','to':'2001-01-01'}).json['records']
    assert len(current)==1 and current[0]['activity']=='training' and past==[]

def test_user_listing_reactivation_and_inspector_expiry(ctx):
    c=ctx['client']; a=ctx['admin']; t=ctx['tokens']; u=ctx['users']
    assert c.get('/api/users',headers=headers(t['staff'])).status_code==403
    assert c.get('/api/users',headers=headers(t['eho'])).status_code==403
    mixed={'email':'mixed@example.test','display_name':'Synthetic mixed','role':'staff','areas':['bistro-foh','creamery'],'password':password()}
    outside=c.post('/api/users',headers=headers(a),json=mixed).json['id']
    admin_list=c.get('/api/users',headers=headers(a)).json
    manager_list=c.get('/api/users',headers=headers(t['manager'])).json
    assert {x['id'] for x in admin_list}>={u['staff'],u['eho'],outside}
    assert {x['id'] for x in manager_list}=={u['staff']}
    assert all('password_hash' not in x for x in admin_list)
    assert c.post(f'/api/users/{outside}/deactivate',headers=headers(t['manager'])).status_code==403
    assert c.post(f"/api/users/{u['staff']}/deactivate",headers=headers(t['manager'])).status_code==204
    assert c.post(f"/api/users/{u['staff']}/reactivate",headers=headers(t['manager'])).status_code==204
    assert c.post('/api/login',json={'email':'staff@example.test','password':ctx['passwords']['staff']}).status_code==401
    issued=c.post(f"/api/users/{u['staff']}/reset-token",headers=headers(t['manager']))
    fresh=password(); assert c.post('/api/reset-password',json={'token':issued.json['token'],'password':fresh}).status_code==204
    assert c.post('/api/login',json={'email':'staff@example.test','password':fresh}).status_code==200
    assert c.post(f"/api/users/{u['staff']}/reactivate",headers=headers(t['manager'])).status_code==409
    assert c.post(f"/api/users/{u['eho']}/deactivate",headers=headers(a)).status_code==204
    assert c.post(f"/api/users/{u['eho']}/reactivate",headers=headers(t['manager']),json={'expires_at':future()}).status_code==403
    assert c.post(f"/api/users/{u['eho']}/reactivate",headers=headers(a),json={}).status_code==400
    assert c.post(f"/api/users/{u['eho']}/reactivate",headers=headers(a),json={'expires_at':future()}).status_code==204
    assert c.post('/api/login',json={'email':'eho@example.test','password':ctx['passwords']['eho']}).status_code==401
    rows=c.get('/api/users',headers=headers(a)).json
    assert next(x for x in rows if x['id']==u['eho'])['active'] is True
