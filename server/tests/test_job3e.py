"""Job 3E synthetic security and historical-integrity tests."""
import json, sqlite3
from datetime import datetime, timezone
from server.tests.test_backend import ctx, headers, password, question, approve_draft, create_equipment, create_checklist

AREA='bistro-foh'; BASE=f'/api/areas/{AREA}'

def second_manager(ctx, areas=None):
    c=ctx['client']; pw=password(); email='second-manager@example.test'
    r=c.post('/api/users',headers=headers(ctx['admin']),json={'email':email,'display_name':'Second fictional manager','role':'manager','password':pw,'areas':areas or [AREA]})
    assert r.status_code==201,r.json
    token=c.post('/api/login',json={'email':email,'password':pw}).json['token']
    return r.json['id'],token

def grant(ctx, area, ident):
    return ctx['client'].post(f'/api/areas/{area}/approval-grants',headers=headers(ctx['admin']),json={'user_id':ident,'enabled':True})

def proposal_path(id, area=AREA): return f'/api/areas/{area}/checklist-proposals/{id}'
def decision(c, id, token, result='approved', area=AREA):
    return c.post(proposal_path(id,area)+'/decision',headers=headers(token),json={'decision':result,'note':'Fictional independent review'})
def submit(c,id,token,area=AREA):return c.post(proposal_path(id,area)+'/submit',headers=headers(token),json={})
def rows(ctx,sql,params=()):
    con=sqlite3.connect(ctx['path']);con.row_factory=sqlite3.Row
    try:return [dict(r) for r in con.execute(sql,params)]
    finally:con.close()

def test_equipment_independent_approval_history_and_bypass(ctx):
    c=ctx['client']; a=ctx['admin']; m=ctx['tokens']['manager']; staff=ctx['tokens']['staff']; eho=ctx['tokens']['eho']
    mid,m2=second_manager(ctx);assert grant(ctx,AREA,mid).status_code==204
    r=create_equipment(c,AREA,m,a,{'name':'Fictional fridge','min_c':0,'max_c':5});eid=r.json['id']
    def read(temp):return c.post(BASE+'/records',headers=headers(staff),json={'activity':'temperature','data':{'equipment_id':eid,'temperature_c':temp},'corrective_action':'Fictional correction'})
    before=read(6);assert before.status_code==201 and before.json['passed'] is False
    r=c.post(f'{BASE}/equipment/{eid}/edit',headers=headers(m),json={'max_c':7,'change_reason':'Fictional review'});assert r.status_code==202
    pid=r.json['proposal_id']; assert c.get(BASE+'/equipment',headers=headers(m)).json[0]['max_c']==5
    assert decision(c,pid,m2).status_code==409 # draft cannot be approved
    assert submit(c,pid,m).status_code==200
    for token in [m,staff,eho]:assert decision(c,pid,token).status_code==403
    assert decision(c,pid,m2,area='deli').status_code in (403,404)
    assert c.post(f'{BASE}/equipment/{eid}/edit',headers=headers(staff),json={'max_c':99}).status_code==403
    assert c.post(f'{BASE}/equipment/{eid}/edit',headers=headers(m),json={'max_c':99}).status_code==400
    assert decision(c,pid,m2).status_code==201
    assert c.get(BASE+'/equipment',headers=headers(m)).json[0]['max_c']==7
    after=read(6);assert after.status_code==201 and after.json['passed'] is True
    data=rows(ctx,'SELECT data FROM records WHERE id IN (?,?) ORDER BY rowid',(before.json['id'],after.json['id']))
    first,second=[json.loads(x['data']) for x in data]
    assert first['limits_at_reading']['max_c']==5 and second['limits_at_reading']['max_c']==7
    assert first['equipment_config_version_id']!=second['equipment_config_version_id']
    configs=rows(ctx,"SELECT * FROM configuration_versions WHERE entity_id=? ORDER BY version",(eid,))
    assert len(configs)==2 and configs[-1]['proposer_id']!=configs[-1]['approver_id'] and configs[-1]['effective_at']
    assert c.post(f'{BASE}/equipment/{eid}/edit',headers=headers(m),json={'name':'Renamed fictional fridge'}).status_code==204

def test_rejection_resubmission_and_owner_self_approval(ctx):
    c=ctx['client'];a=ctx['admin'];m=ctx['tokens']['manager'];mid,m2=second_manager(ctx)
    r=create_equipment(c,AREA,m,a,{'name':'Second fridge','min_c':0,'max_c':4});eid=r.json['id']
    def draft(value,token):
        r=c.post(f'{BASE}/equipment/{eid}/edit',headers=headers(token),json={'max_c':value,'change_reason':'Fictional reason'});assert r.status_code==202;return r.json['proposal_id']
    p=draft(6,m);assert submit(c,p,m).status_code==200
    assert decision(c,p,m2).status_code==403 # assigned but not granted
    assert c.post(proposal_path(p)+'/decision',headers=headers(a),json={'decision':'rejected','note':''}).status_code==400
    assert decision(c,p,a,'rejected').status_code==201
    assert c.get(BASE+'/equipment',headers=headers(a)).json[0]['max_c']==4
    revised=draft(5,m);assert revised!=p and submit(c,revised,m).status_code==200
    assert decision(c,revised,a).status_code==201
    owner=draft(6,a);assert submit(c,owner,a).status_code==200
    assert decision(c,owner,a).status_code==403
    assert decision(c,owner,ctx['second_admin']).status_code==201
    p_rows=rows(ctx,'SELECT p.id,d.decision,d.note FROM checklist_proposals p LEFT JOIN checklist_decisions d ON d.proposal_id=p.id WHERE p.id IN (?,?)',(p,revised))
    assert {r['decision'] for r in p_rows}=={'rejected','approved'}
    audit=rows(ctx,'SELECT event FROM audit WHERE entity_id IN (?,?,?)',(p,revised,owner))
    assert {'proposal_drafted','proposal_submitted','proposal_rejected','proposal_approved'} <= {x['event'] for x in audit}

def test_task_limits_active_unchanged_completion_snapshot_and_stale(ctx):
    c=ctx['client'];a=ctx['admin'];m=ctx['tokens']['manager'];staff=ctx['tokens']['staff']
    payload={'title':'Fictional cook check','category':'temperature','requires_temperature':True,'min_c':75,'change_reason':'Initial fictitious control'}
    r=c.post(BASE+'/tasks',headers=headers(m),json=payload);assert r.status_code==201;r=r.json;tid=r['id'];pid=r['proposal_id']
    assert c.get(BASE+'/tasks',headers=headers(m)).json[0]['active'] is False
    approve_draft(c,AREA,pid,m,a)
    completed=c.post(f'{BASE}/tasks/{tid}/complete',headers=headers(staff),json={'passed':True,'temperature_c':76});assert completed.status_code==201
    draft=c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'min_c':80,'change_reason':'Fictional control update'});assert draft.status_code==202
    pid=draft.json['proposal_id'];assert c.get(BASE+'/tasks',headers=headers(m)).json[0]['min_c']==75
    assert submit(c,pid,m).status_code==200 and decision(c,pid,a).status_code==201
    assert c.get(BASE+'/tasks',headers=headers(m)).json[0]['min_c']==80
    saved=json.loads(rows(ctx,'SELECT data FROM records WHERE id=?',(completed.json['id'],))[0]['data'])
    assert saved['task_snapshot']['min_c']==75 and saved['task_snapshot']['config_version_id']
    assert c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'title':'Renamed fictional task'}).status_code==204
    draft=c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'min_c':81,'change_reason':'Fictional revision'}).json['proposal_id']
    assert c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'title':'Changed while draft pending'}).status_code==204
    assert submit(c,draft,m).status_code==409
    proposal=next(x for x in c.get(BASE+'/checklist-proposals',headers=headers(m)).json if x['id']==draft);assert proposal['status']=='superseded'

def test_checklist_rejection_revised_version_and_history(ctx):
    c=ctx['client'];a=ctx['admin'];m=ctx['tokens']['manager'];staff=ctx['tokens']['staff']
    v=create_checklist(c,m,a); oldid=v['id']; qs=question('Fictional check updated');qs['max']=8
    r=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':1,'change':'Fictional limit review','questions':[qs]});assert r.status_code==202
    p=r.json['id'];assert submit(c,p,m).status_code==200
    assert decision(c,p,m).status_code==403 and decision(c,p,a,'rejected').status_code==201
    assert c.get(BASE+'/checklists/opening',headers=headers(m)).json[0]['id']==oldid
    qs['max']=7;r=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':1,'change':'Fictional revision','questions':[qs]});assert r.status_code==202 and r.json['id']!=p
    approve_draft(c,AREA,r.json['id'],m,a)
    versions=c.get(BASE+'/checklists/opening',headers=headers(staff)).json
    assert len(versions)==2 and versions[0]['questions'][0]['max']==7 and versions[1]['questions'][0]['max']==5
    assert c.post(BASE+'/checklists/opening',headers=headers(staff),json={'base_version':2,'questions':[qs],'change':'attempt'}).status_code==403

def test_initial_controlled_placeholder_cannot_be_activated_directly(ctx):
    c=ctx['client'];m=ctx['tokens']['manager'];a=ctx['admin']
    r=c.post(BASE+'/equipment',headers=headers(m),json={'name':'Fictional unapproved fridge','max_c':5,'change_reason':'Fictional initial control'});assert r.status_code==201
    eid=r.json['id'];pid=r.json['proposal_id']
    assert c.post(f'{BASE}/equipment/{eid}/edit',headers=headers(m),json={'active':True}).status_code==409
    r=c.post(BASE+'/tasks',headers=headers(m),json={'title':'Fictional unapproved task','requires_temperature':True,'min_c':70,'change_reason':'Fictional initial control'});assert r.status_code==201
    tid=r.json['id'];tp=r.json['proposal_id']
    assert c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'active':True}).status_code==409
    approve_draft(c,AREA,pid,m,a);approve_draft(c,AREA,tp,m,a)
    assert next(x for x in c.get(BASE+'/equipment',headers=headers(m)).json if x['id']==eid)['active']==1
    assert next(x for x in c.get(BASE+'/tasks',headers=headers(m)).json if x['id']==tid)['active'] is True
