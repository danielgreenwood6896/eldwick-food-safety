"""Job 3E synthetic security and historical-integrity tests."""
import json, sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier
import pytest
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
    pending=read(6);assert pending.status_code==201 and pending.json['passed'] is False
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
    draft=c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'min_c':80,'change_reason':'Fictional control update'});assert draft.status_code==202
    pid=draft.json['proposal_id'];assert c.get(BASE+'/tasks',headers=headers(m)).json[0]['min_c']==75
    completed=c.post(f'{BASE}/tasks/{tid}/complete',headers=headers(staff),json={'passed':True,'temperature_c':76});assert completed.status_code==201 and completed.json['passed'] is True
    assert submit(c,pid,m).status_code==200 and decision(c,pid,a).status_code==201
    assert c.get(BASE+'/tasks',headers=headers(m)).json[0]['min_c']==80
    saved=json.loads(rows(ctx,'SELECT data FROM records WHERE id=?',(completed.json['id'],))[0]['data'])
    assert saved['task_snapshot']['min_c']==75 and saved['task_snapshot']['config_version_id']
    assert c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'title':'Renamed fictional task'}).status_code==204
    draft=c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'min_c':81,'change_reason':'Fictional revision'}).json['proposal_id']
    assert c.post(f'{BASE}/tasks/{tid}/edit',headers=headers(m),json={'title':'Changed while draft pending'}).status_code==204
    assert submit(c,draft,m).status_code==409
    proposal=next(x for x in c.get(BASE+'/checklist-proposals',headers=headers(m)).json if x['id']==draft);assert proposal['status']=='superseded'

def test_optional_task_deadlines_preserve_edits_and_safety_approval(ctx):
    c=ctx['client'];m=ctx['tokens']['manager'];a=ctx['admin']
    created=c.post(BASE+'/tasks',headers=headers(m),json={'title':'Fictional undated task'})
    assert created.status_code==201
    ident=created.json['id']
    assert next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==ident)['deadline'] is None
    path=f'{BASE}/tasks/{ident}/edit'
    assert c.post(path,headers=headers(m),json={'title':'Fictional renamed undated task'}).status_code==204
    task=next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==ident)
    assert task['title']=='Fictional renamed undated task' and task['deadline'] is None
    assert c.post(path,headers=headers(m),json={'deadline':''}).status_code==400
    assert c.post(path,headers=headers(m),json={'deadline':'09:15'}).status_code==204
    assert c.post(path,headers=headers(m),json={'title':'Fictional dated task edit'}).status_code==204
    task=next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==ident)
    assert task['title']=='Fictional dated task edit' and task['deadline']=='09:15'
    assert c.post(path,headers=headers(m),json={'deadline':None}).status_code==204
    assert next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==ident)['deadline'] is None

    critical=c.post(BASE+'/tasks',headers=headers(m),json={'title':'Fictional safety-critical task','safety_critical':True,'change_reason':'Fictional initial control'})
    assert critical.status_code==201
    critical_id=critical.json['id'];critical_path=f'{BASE}/tasks/{critical_id}/edit'
    approve_draft(c,AREA,critical.json['proposal_id'],m,a)
    assert c.post(critical_path,headers=headers(m),json={'title':'Fictional renamed safety task'}).status_code==204
    assert next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==critical_id)['deadline'] is None
    assert c.post(critical_path,headers=headers(m),json={'deadline':'10:00'}).status_code==400
    addition=c.post(critical_path,headers=headers(m),json={'deadline':'10:00','change_reason':'Fictional deadline addition'})
    assert addition.status_code==202
    assert next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==critical_id)['deadline'] is None
    approve_draft(c,AREA,addition.json['proposal_id'],m,a)
    assert c.post(critical_path,headers=headers(m),json={'title':'Fictional renamed dated safety task'}).status_code==204
    assert next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==critical_id)['deadline']=='10:00'
    assert c.post(critical_path,headers=headers(m),json={'deadline':'10:30'}).status_code==400
    change=c.post(critical_path,headers=headers(m),json={'deadline':'10:30','change_reason':'Fictional deadline change'})
    assert change.status_code==202
    approve_draft(c,AREA,change.json['proposal_id'],m,a)
    assert c.post(critical_path,headers=headers(m),json={'deadline':None}).status_code==400
    removal=c.post(critical_path,headers=headers(m),json={'deadline':None,'change_reason':'Fictional deadline removal'})
    assert removal.status_code==202
    approve_draft(c,AREA,removal.json['proposal_id'],m,a)
    assert next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==critical_id)['deadline'] is None
    assert c.post(critical_path,headers=headers(m),json={'min_c':70}).status_code==400
    threshold=c.post(critical_path,headers=headers(m),json={'min_c':70,'change_reason':'Fictional safety threshold'})
    assert threshold.status_code==202
    approve_draft(c,AREA,threshold.json['proposal_id'],m,a)
    task=next(t for t in c.get(BASE+'/tasks',headers=headers(m)).json if t['id']==critical_id)
    assert task['safety_critical'] is True and task['min_c']==70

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

def test_mandatory_question_removal_is_rejected_then_independently_approved(ctx):
    c=ctx['client'];a=ctx['admin'];m=ctx['tokens']['manager'];staff=ctx['tokens']['staff'];eho=ctx['tokens']['eho']
    required=question('Fictional mandatory question to retain in history')
    optional={**required,'id':'optional-history-question','text':'Fictional optional question','mandatory':False,'temperature':False,'note':False,'min':None,'max':None}
    initial=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':0,'change':'Fictional initial checklist','questions':[required,optional]})
    assert initial.status_code==202
    version=approve_draft(c,AREA,initial.json['id'],m,a)['id']
    record=c.post(BASE+'/records',headers=headers(staff),json={'activity':'opening','checklist_version_id':version,'data':{'answers':{'q1':{'answer':'Yes','temperature_c':3,'note':'Fictional historical note'}}}})
    assert record.status_code==201

    def remove_required(change):
        response=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':1,'change':change,'questions':[optional]})
        assert response.status_code==202
        proposal_id=response.json['id']
        assert c.get(BASE+'/checklist-proposals',headers=headers(m)).json[0]['status']=='draft'
        assert submit(c,proposal_id,m).status_code==200
        return proposal_id

    first=remove_required('Fictional mandatory question removal for rejection')
    for token in (staff,eho):
        assert c.post(BASE+'/checklists/opening',headers=headers(token),json={'base_version':1,'change':'Fictional direct removal bypass','questions':[optional]}).status_code==403
    assert decision(c,first,m).status_code==403
    assert decision(c,first,a,'rejected').status_code==201
    assert decision(c,first,a).status_code==409
    published=c.get(BASE+'/checklists/opening',headers=headers(m)).json
    assert len(published)==1 and published[0]['id']==version and published[0]['questions']==[required,optional]

    second=remove_required('Fictional mandatory question removal for approval')
    approved=decision(c,second,a)
    assert approved.status_code==201 and approved.json['version']==2
    assert decision(c,second,a).status_code==409
    versions=c.get(BASE+'/checklists/opening',headers=headers(m)).json
    assert len(versions)==2 and versions[0]['questions']==[optional] and versions[1]['questions']==[required,optional]
    saved=rows(ctx,'SELECT checklist_version_id,data FROM records WHERE id=?',(record.json['id'],))
    assert saved[0]['checklist_version_id']==version
    assert json.loads(saved[0]['data'])['answers']['q1']['note']=='Fictional historical note'
    assert rows(ctx,'SELECT decision FROM checklist_decisions WHERE proposal_id=?',(first,))==[{'decision':'rejected'}]
    assert rows(ctx,'SELECT decision,version_id FROM checklist_decisions WHERE proposal_id=?',(second,))==[{'decision':'approved','version_id':approved.json['id']}]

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

@pytest.mark.parametrize('change',('deactivate','delete','demote','reduce_frequency'))
def test_existing_mandatory_question_changes_require_independent_approval(ctx,change):
    c=ctx['client'];m=ctx['tokens']['manager'];a=ctx['admin'];staff=ctx['tokens']['staff']
    required={'id':'required-control','text':'Fictional mandatory safety check','instructions':'','recurrence':'daily','active':True,'mandatory':True,'temperature':False,'note':False,'photo':False,'min':None,'max':None}
    optional={**required,'id':'optional-control','text':'Fictional optional note','mandatory':False}
    first=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':0,'change':'Fictional initial version','questions':[required,optional]})
    assert first.status_code==202
    version=approve_draft(c,AREA,first.json['id'],m,a)['id']
    prior=c.post(BASE+'/records',headers=headers(staff),json={'activity':'opening','checklist_version_id':version,'data':{'answers':{'required-control':{'answer':'Yes'}}}})
    assert prior.status_code==201

    changed=[dict(required),dict(optional)]
    if change=='deactivate': changed[0]['active']=False
    elif change=='delete': changed.pop(0)
    elif change=='demote': changed[0]['mandatory']=False
    else: changed[0]['recurrence']='monthly'
    draft=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':1,'change':'Fictional safety-control revision','questions':changed})
    assert draft.status_code==202
    proposal=draft.json['id']
    assert c.get(BASE+'/checklists/opening',headers=headers(m)).json[0]['id']==version
    while_pending=c.post(BASE+'/records',headers=headers(staff),json={'activity':'opening','checklist_version_id':version,'data':{'answers':{'required-control':{'answer':'Yes'}}}})
    assert while_pending.status_code==201
    assert submit(c,proposal,m).status_code==200
    assert decision(c,proposal,m).status_code==403
    assert decision(c,proposal,a).status_code==201
    latest=c.get(BASE+'/checklists/opening',headers=headers(m)).json[0]
    assert latest['version']==2 and latest['questions']==changed
    saved=rows(ctx,'SELECT checklist_version_id FROM records WHERE id IN (?,?)',(prior.json['id'],while_pending.json['id']))
    assert [r['checklist_version_id'] for r in saved]==[version,version]

def test_new_mandatory_question_requires_approval_but_optional_addition_does_not(ctx):
    c=ctx['client'];m=ctx['tokens']['manager'];a=ctx['admin']
    optional={'id':'optional-control','text':'Fictional optional question','instructions':'','recurrence':'daily','active':True,'mandatory':False,'temperature':False,'note':False,'photo':False,'min':None,'max':None}
    first=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':0,'change':'Fictional optional baseline','questions':[optional]})
    assert first.status_code==201 and first.json['version']==1

    second_optional={**optional,'id':'optional-control-two','text':'Fictional second optional question'}
    added_optional=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':1,'change':'Fictional optional addition','questions':[optional,second_optional]})
    assert added_optional.status_code==201 and added_optional.json['version']==2

    mandatory={**optional,'id':'mandatory-control','text':'Fictional mandatory control','mandatory':True}
    draft=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':2,'change':'Fictional mandatory addition','questions':[optional,second_optional,mandatory]})
    assert draft.status_code==202
    assert c.get(BASE+'/checklists/opening',headers=headers(m)).json[0]['version']==2
    assert submit(c,draft.json['id'],m).status_code==200
    assert decision(c,draft.json['id'],m).status_code==403
    assert decision(c,draft.json['id'],a).status_code==201
    latest=c.get(BASE+'/checklists/opening',headers=headers(m)).json[0]
    assert latest['version']==3 and latest['questions']==[optional,second_optional,mandatory]

def test_ordinary_optional_checklist_edits_remain_direct(ctx):
    c=ctx['client'];m=ctx['tokens']['manager']
    optional={'id':'optional-control','text':'Fictional optional question','instructions':'','recurrence':'daily','active':True,'mandatory':False,'temperature':False,'note':False,'photo':False,'min':None,'max':None}
    first=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':0,'change':'Fictional initial version','questions':[optional]})
    assert first.status_code==201
    optional['text']='Fictional revised optional question'
    edited=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':1,'change':'Fictional ordinary edit','questions':[optional]})
    assert edited.status_code==201 and edited.json['version']==2

@pytest.mark.parametrize(('kind','field','initial','updated'),[
    ('equipment','min_c',0,1),('equipment','max_c',5,4),
    ('task','min_c',70,71),('task','max_c',90,89),
    ('checklist','min',0,1),('checklist','max',5,4),
])
def test_every_temperature_threshold_edit_requires_approval(ctx,kind,field,initial,updated):
    c=ctx['client'];m=ctx['tokens']['manager'];a=ctx['admin']
    if kind=='equipment':
        created=create_equipment(c,AREA,m,a,{'name':'Fictional threshold fridge','min_c':0,'max_c':5})
        ident=created.json['id'];path=f'{BASE}/equipment/{ident}/edit'
        original=c.get(BASE+'/equipment',headers=headers(m)).json[0][field]
        assert c.post(path,headers=headers(m),json={field:updated}).status_code==400
        assert c.post(path,headers=headers(ctx['tokens']['staff']),json={field:updated,'change_reason':'Fictional unauthorized bypass'}).status_code==403
        proposal=c.post(path,headers=headers(m),json={field:updated,'change_reason':'Fictional threshold review'})
        active=lambda:c.get(BASE+'/equipment',headers=headers(m)).json[0][field]
        read=lambda value:c.post(BASE+'/records',headers=headers(ctx['tokens']['staff']),json={'activity':'temperature','data':{'equipment_id':ident,'temperature_c':value},'corrective_action':'Fictional corrective action'})
    elif kind=='task':
        created=c.post(BASE+'/tasks',headers=headers(m),json={'title':'Fictional threshold task','category':'temperature','requires_temperature':True,'min_c':70,'max_c':90,'change_reason':'Fictional initial threshold'})
        assert created.status_code==201
        ident=created.json['id'];approve_draft(c,AREA,created.json['proposal_id'],m,a)
        original=c.get(BASE+'/tasks',headers=headers(m)).json[0][field]
        path=f'{BASE}/tasks/{ident}/edit'
        assert c.post(path,headers=headers(m),json={field:updated}).status_code==400
        assert c.post(path,headers=headers(ctx['tokens']['staff']),json={field:updated,'change_reason':'Fictional unauthorized bypass'}).status_code==403
        proposal=c.post(f'{BASE}/tasks/{ident}/edit',headers=headers(m),json={field:updated,'change_reason':'Fictional threshold review'})
        active=lambda:c.get(BASE+'/tasks',headers=headers(m)).json[0][field]
        complete=lambda task_id,value:c.post(f'{BASE}/tasks/{task_id}/complete',headers=headers(ctx['tokens']['staff']),json={'passed':True,'temperature_c':value,'corrective_action':'Fictional corrective action'})
    else:
        question_data=question('Fictional threshold question')
        question_data[field]=initial
        created=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':0,'change':'Fictional initial threshold','questions':[question_data]})
        assert created.status_code==202
        version=approve_draft(c,AREA,created.json['id'],m,a)
        original=c.get(BASE+'/checklists/opening',headers=headers(m)).json[0]['questions'][0][field]
        question_data[field]=updated
        proposal=c.post(BASE+'/checklists/opening',headers=headers(m),json={'base_version':1,'change':'Fictional threshold review','questions':[question_data]})
        active=lambda:c.get(BASE+'/checklists/opening',headers=headers(m)).json[0]['questions'][0][field]
        read=lambda version_id:c.post(BASE+'/records',headers=headers(ctx['tokens']['staff']),json={'activity':'opening','checklist_version_id':version_id,'data':{'answers':{'q1':{'answer':'Yes','temperature_c':initial,'note':'Fictional measurement'}}},'corrective_action':'Fictional corrective action'})
    assert proposal.status_code==202
    proposal_id=proposal.json['id'] if kind=='checklist' else proposal.json['proposal_id']
    assert original==initial and active()==initial
    if kind=='equipment': assert read(initial).json['passed'] is True
    elif kind=='task': assert complete(ident,initial).json['passed'] is True
    else:
        during=read(version['id'])
        assert during.status_code==201 and during.json['passed'] is True
    assert submit(c,proposal_id,m).status_code==200
    assert decision(c,proposal_id,a).status_code==201
    assert active()==updated
    if kind=='equipment': assert read(initial).json['passed'] is False
    elif kind=='task':
        new_min=updated if field=='min_c' else 70
        new_max=updated if field=='max_c' else 90
        recreated=c.post(BASE+'/tasks',headers=headers(m),json={'title':'Fictional approved threshold task','category':'temperature','requires_temperature':True,'min_c':new_min,'max_c':new_max,'change_reason':'Fictional control setup'})
        assert recreated.status_code==201
        approve_draft(c,AREA,recreated.json['proposal_id'],m,a)
        outside=complete(recreated.json['id'],initial)
        assert outside.status_code==201 and outside.json['passed'] is False
    else:
        latest=c.get(BASE+'/checklists/opening',headers=headers(m)).json[0]
        after=read(latest['id'])
        assert after.status_code==201 and after.json['passed'] is False
        history=rows(ctx,'SELECT checklist_version_id FROM records WHERE id=?',(during.json['id'],))
        assert history==[{'checklist_version_id':version['id']}]

def test_concurrent_approvals_activate_once_and_reject_superseded_configs(ctx):
    c=ctx['client'];m=ctx['tokens']['manager'];a=ctx['admin']
    reviewer_id,reviewer=second_manager(ctx)
    assert grant(ctx,AREA,reviewer_id).status_code==204
    equipment=create_equipment(c,AREA,m,a,{'name':'Fictional concurrent fridge','min_c':0,'max_c':5})
    ident=equipment.json['id']

    def draft(limit):
        response=c.post(f'{BASE}/equipment/{ident}/edit',headers=headers(m),json={'max_c':limit,'change_reason':'Fictional concurrency check'})
        assert response.status_code==202
        assert submit(c,response.json['proposal_id'],m).status_code==200
        return response.json['proposal_id']

    def concurrent_decisions(proposal_id):
        barrier=Barrier(2)
        def decide(token):
            client=ctx['app'].test_client()
            barrier.wait(timeout=5)
            return client.post(proposal_path(proposal_id)+'/decision',headers=headers(token),json={'decision':'approved','note':'Fictional concurrent review'})
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(decide,(a,reviewer)))
        return sorted(result.status_code for result in results)

    first,stale=draft(6),draft(7)
    assert c.get(BASE+'/equipment',headers=headers(m)).json[0]['max_c']==5
    assert concurrent_decisions(first)==[201,409]
    proposals={item['id']:item for item in c.get(BASE+'/checklist-proposals',headers=headers(m)).json}
    assert proposals[first]['status']=='approved' and proposals[stale]['status']=='superseded'
    assert decision(c,stale,reviewer).status_code==409
    assert c.get(BASE+'/equipment',headers=headers(m)).json[0]['max_c']==6
    assert decision(c,first,a).status_code==409

    duplicate=draft(8)
    assert concurrent_decisions(duplicate)==[201,409]
    assert rows(ctx,'SELECT proposal_id FROM checklist_decisions WHERE proposal_id=?',(duplicate,))==[{'proposal_id':duplicate}]
    assert rows(ctx,'SELECT id FROM configuration_versions WHERE entity_id=?',(ident,)) and len(rows(ctx,'SELECT id FROM configuration_versions WHERE entity_id=?',(ident,)))==3
