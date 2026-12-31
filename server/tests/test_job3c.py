"""Synthetic Job 3C administrative and scheduling regression tests."""
import sqlite3
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo
from server.tests.test_backend import ctx, headers, password, create_equipment, approve_draft
from server.schedules import deadline_instant, task_due

P='/api/areas/bistro-foh'

def test_user_edit_reassignment_and_permissions(ctx):
    c=ctx['client']; a=ctx['admin']; t=ctx['tokens']; u=ctx['users']; staff=u['staff']
    assert c.post('/api/users',headers=headers(t['staff']),json={}).status_code==403
    req={'email':'staff2@example.test','display_name':'Synthetic amended','role':'staff','areas':['bistro-foh','deli']}
    assert c.post(f'/api/users/{staff}/edit',headers=headers(t['manager']),json={**req,'role':'admin'}).status_code==403
    assert c.post(f'/api/users/{staff}/edit',headers=headers(t['manager']),json={**req,'areas':['creamery']}).status_code==400
    assert c.post(f'/api/users/{staff}/edit',headers=headers(t['eho']),json=req).status_code==403
    assert c.post(f'/api/users/{staff}/edit',headers=headers(t['manager']),json=req).status_code==204
    assert c.get('/api/me',headers=headers(t['staff'])).status_code==401
    user=next(x for x in c.get('/api/users',headers=headers(a)).json if x['id']==staff)
    assert user['areas']==['bistro-foh','deli'] and user['display_name']=='Synthetic amended'
    create={'email':'created@example.test','display_name':'New fictional staff','role':'staff','areas':['deli']}
    r=c.post('/api/users',headers=headers(t['manager']),json=create);assert r.status_code==201
    assert c.post(f"/api/users/{r.json['id']}/reset-token",headers=headers(t['manager'])).status_code==200
    assert c.post(f"/api/users/{r.json['id']}/deactivate",headers=headers(t['manager'])).status_code==204

def test_equipment_edit_deactivate_and_historical_snapshot(ctx):
    c=ctx['client'];t=ctx['tokens'];a=ctx['admin']
    eq=create_equipment(c,'bistro-foh',t['manager'],a,{'name':'Fictional fridge','category':'Fridge','min_c':0,'max_c':5,'monitoring_frequency':'twice daily'});assert eq.status_code==201
    ident=eq.json['id']
    rec=c.post(P+'/records',headers=headers(t['staff']),json={'activity':'temperature','data':{'equipment_id':ident,'temperature_c':4}});assert rec.status_code==201
    assert c.post(P+f'/equipment/{ident}/edit',headers=headers(t['staff']),json={'name':'bad'}).status_code==403
    assert c.post(P+f'/equipment/{ident}/edit',headers=headers(t['eho']),json={'name':'bad'}).status_code==403
    assert c.post(f'/api/areas/creamery/equipment/{ident}/edit',headers=headers(t['manager']),json={'name':'bad'}).status_code==403
    edit=c.post(P+f'/equipment/{ident}/edit',headers=headers(t['manager']),json={'name':'Renamed fictional fridge','min_c':1,'max_c':4,'active':False,'change_reason':'Synthetic edit'});assert edit.status_code==202
    approve_draft(c,'bistro-foh',edit.json['proposal_id'],t['manager'],a)
    equipment=next(x for x in c.get(P+'/equipment',headers=headers(a)).json if x['id']==ident);assert not equipment['active'] and equipment['max_c']==4
    assert c.post(P+'/records',headers=headers(t['staff']),json={'activity':'temperature','data':{'equipment_id':ident,'temperature_c':3}}).status_code==404
    today=datetime.now(ZoneInfo('Europe/London')).date().isoformat()
    row=next(x for x in c.get(P+'/records',headers=headers(t['eho']),query_string={'from':today,'to':today}).json['records'] if x['id']==rec.json['id'])
    assert row['data']['equipment_name_at_reading']=='Fictional fridge'
    assert row['data']['limits_at_reading']=={'min_c':0,'max_c':5}

def test_task_deadline_edits_permissions_completion_and_restart(ctx):
    c=ctx['client'];a=ctx['admin'];t=ctx['tokens']; staff=ctx['users']['staff']
    data={'title':'Synthetic morning task','recurrence':'daily','category':'opening','deadline':'10:30','assigned_user_id':staff,'instructions':'Test only','mandatory':True}
    assert c.post(P+'/tasks',headers=headers(t['eho']),json=data).status_code==403
    assert c.post('/api/areas/creamery/tasks',headers=headers(t['manager']),json=data).status_code==403
    r=c.post(P+'/tasks',headers=headers(t['manager']),json=data);assert r.status_code==201; ident=r.json['id']
    assert c.post(P+'/tasks',headers=headers(t['manager']),json={**data,'unknown':'not accepted'}).status_code==400
    assert c.post(P+f'/tasks/{ident}/edit',headers=headers(t['manager']),json={'title':'Edited synthetic task'}).status_code==204
    rows=c.get(P+'/tasks',headers=headers(t['staff'])).json;assert rows[0]['deadline']=='10:30' and rows[0]['title']=='Edited synthetic task'
    assert c.post(P+f'/tasks/{ident}/complete',headers=headers(t['eho']),json={'passed':True}).status_code==403
    assert c.post(P+f'/tasks/{ident}/complete',headers=headers(t['staff']),json={'passed':False}).status_code==400
    completed=c.post(P+f'/tasks/{ident}/complete',headers=headers(t['staff']),json={'passed':False,'corrective_action':'Fictional action'});assert completed.status_code==201
    assert c.post(P+f'/tasks/{ident}/complete',headers=headers(t['staff']),json={'passed':True}).status_code==409
    assert c.get(P+'/tasks/today',headers=headers(t['staff'])).json[0]['status']=='COMPLETE'
    today=datetime.now(ZoneInfo('Europe/London')).date().isoformat()
    record=next(x for x in c.get(P+'/records',headers=headers(a),query_string={'from':today,'to':today}).json['records'] if x['id']==completed.json['id'])
    assert record['data']['task_snapshot']['deadline']=='10:30' and record['display_name']=='Synthetic staff' and record['corrective_action']=='Fictional action'
    assert c.post(P+f'/tasks/{ident}/edit',headers=headers(t['manager']),json={'deadline':'11:00','active':False}).status_code==204
    assert record['data']['task_snapshot']['deadline']=='10:30'
    from server.core import create_app
    restarted=create_app({'TESTING':True,'DATABASE':ctx['path']}).test_client()
    assert restarted.get(P+'/tasks',headers=headers(a)).json[0]['deadline']=='11:00'
    with sqlite3.connect(ctx['path']) as con:
        try: con.execute('DELETE FROM task_completions'); assert False
        except sqlite3.IntegrityError: pass

def test_schedule_closed_days_weekdays_and_dst(ctx):
    c=ctx['client'];t=ctx['tokens'];a=ctx['admin'];today=datetime.now(ZoneInfo('Europe/London')).date()
    assert c.post(P+'/schedule',headers=headers(t['staff']),json={'closed_weekdays':[today.weekday()],'holidays':[]}).status_code==403
    assert c.post(P+'/schedule',headers=headers(t['manager']),json={'closed_weekdays':[today.weekday()],'holidays':['2026-12-25']}).status_code==204
    assert c.get(P+'/schedule',headers=headers(a)).json['holidays']==['2026-12-25']
    assert c.post(P+'/tasks',headers=headers(a),json={'title':'Closed example','recurrence':'daily','deadline':'10:00'}).status_code==201
    assert c.get(P+'/tasks/today',headers=headers(a)).json[0]['status']=='CLOSED'
    assert deadline_instant(date(2026,3,29),'10:30').isoformat()=='2026-03-29T09:30:00+00:00'
    assert deadline_instant(date(2026,10,25),'10:30').isoformat()=='2026-10-25T10:30:00+00:00'
    assert deadline_instant(date(2026,3,29),'01:30') is None
    assert deadline_instant(date(2026,10,25),'01:30') is None
    row={'active':1,'anchor_date':'2026-01-01','recurrence':'four_weekly','weekdays':'[]','interval_days':None}
    assert task_due(row,date(2026,1,29)) and not task_due(row,date(2026,1,30))

def test_existing_database_additive_migration(tmp_path):
    from pathlib import Path
    from server.core import create_app
    path=tmp_path/'old.sqlite3'; con=sqlite3.connect(path);con.executescript(Path('server/schema.sql').read_text())
    con.execute("INSERT INTO areas(id,name) VALUES('deli','The Deli')")
    con.execute("INSERT INTO equipment(id,area_id,name,min_c,max_c) VALUES('old','deli','Existing',0,5)")
    con.commit();con.close()
    create_app({'TESTING':True,'DATABASE':str(path)})
    create_app({'TESTING':True,'DATABASE':str(path)})
    con=sqlite3.connect(path); row=con.execute('SELECT name,min_c,max_c,category FROM equipment WHERE id=?',('old',)).fetchone();con.close()
    assert row==('Existing',0.0,5.0,'Other')

def test_scheduler_captured_notifications_idempotent_and_immutable_report(ctx):
    import json
    from server.management_reports import tick
    c=ctx['client'];t=ctx['tokens'];a=ctx['admin']; day=date(2026,6,15)
    # Manager supervises FOH and Deli only. Closure excludes Deli from alerts.
    assert c.post('/api/areas/deli/schedule',headers=headers(a),json={'closed_weekdays':[0],'holidays':[]}).status_code==204
    for area in ['bistro-foh','deli','creamery']:
        for kind in ['opening','afternoon']:
            r=c.post(f'/api/areas/{area}/tasks',headers=headers(a),json={'title':f'Fictional {area} {kind}','recurrence':'daily','category':kind,'deadline':'09:30' if kind=='opening' else '14:30'});assert r.status_code==201
    con=sqlite3.connect(ctx['path'],isolation_level=None);con.row_factory=sqlite3.Row;con.execute('PRAGMA foreign_keys=ON')
    before=datetime(2026,6,15,8,59,tzinfo=timezone.utc)
    at10=datetime(2026,6,15,9,0,tzinfo=timezone.utc) # 10:00 BST
    at15=datetime(2026,6,15,14,0,tzinfo=timezone.utc)
    at18=datetime(2026,6,15,17,0,tzinfo=timezone.utc)
    assert tick(con,before)['captured']==0
    assert tick(con,at10)['captured']==1
    assert tick(con,at10)['captured']==0
    event=con.execute('SELECT * FROM notification_outbox').fetchone();payload=json.loads(event['payload'])
    assert event['kind']=='morning' and event['area_id']=='bistro-foh' and event['recipient_id']==ctx['users']['manager']
    assert payload['tasks'][0]['deadline']=='09:30' and payload['tasks'][0]['status']=='INCOMPLETE'
    assert tick(con,at15)['captured']==1
    assert tick(con,at15)['captured']==0
    assert [r['kind'] for r in con.execute('SELECT * FROM notification_outbox ORDER BY trigger_at')]==['morning','afternoon']
    assert tick(con,at18)['report_created'] is True
    report=json.loads(con.execute('SELECT payload FROM daily_report_snapshots').fetchone()[0])
    assert len(report['areas'])==4
    deli=next(x for x in report['areas'] if x['area']=='deli'); foh=next(x for x in report['areas'] if x['area']=='bistro-foh')
    assert deli['categories']['opening']=='CLOSED' and foh['categories']['opening']=='OVERDUE'
    assert len(foh['escalations'])==2 and foh['unresolved_incidents']==[]
    old=json.dumps(report,sort_keys=True)
    con.execute("UPDATE scheduled_tasks SET title='Changed later' WHERE area_id='bistro-foh'")
    assert json.dumps(json.loads(con.execute('SELECT payload FROM daily_report_snapshots').fetchone()[0]),sort_keys=True)==old
    assert tick(con,at18)['report_created'] is False
    try:con.execute('DELETE FROM daily_report_snapshots');assert False
    except sqlite3.IntegrityError:pass
    con.close()
    assert c.get('/api/daily-reports',headers=headers(t['staff'])).status_code==403
    assert c.get('/api/daily-reports?area=creamery',headers=headers(t['manager'])).status_code==403
    manager_reports=c.get('/api/daily-reports?area=bistro-foh',headers=headers(t['manager'])).json
    assert len(manager_reports[0]['areas'])==1
    assert c.post('/api/jobs/run',headers=headers(t['eho'])).status_code==403

def test_scheduler_completed_task_and_daylight_rules(ctx):
    import json
    from server.management_reports import tick
    c=ctx['client'];a=ctx['admin'];staff=ctx['users']['staff']; day='2026-10-26'
    r=c.post(P+'/tasks',headers=headers(a),json={'title':'Completed fictional morning','category':'opening','recurrence':'daily','deadline':'09:00','assigned_user_id':staff});task=r.json['id']
    con=sqlite3.connect(ctx['path'],isolation_level=None);con.row_factory=sqlite3.Row;con.execute('PRAGMA foreign_keys=ON')
    con.execute("INSERT INTO records(id,area_id,activity,user_id,display_name,submitted_at,passed,data) VALUES('fake-rec','bistro-foh','task',?,'Synthetic staff','2026-10-26T08:30:00.000Z',1,?)",(staff,json.dumps({'task_snapshot':{'deadline':'09:00'}})))
    con.execute("INSERT INTO task_completions(id,task_id,area_id,scheduled_for,record_id) VALUES('fake-completion',?,'bistro-foh',?,'fake-rec')",(task,day))
    assert tick(con,datetime(2026,10,26,10,0,tzinfo=timezone.utc))['captured']==0
    con.close()

def test_fake_smtp_failure_retry_and_recipient_revocation(ctx):
    from server.management_reports import tick
    from server.notification_delivery import dispatch
    c=ctx['client'];a=ctx['admin']; day=datetime(2026,6,15,9,0,tzinfo=timezone.utc)
    c.post(P+'/tasks',headers=headers(a),json={'title':'SMTP fictional','category':'opening','recurrence':'daily','deadline':'09:30'})
    con=sqlite3.connect(ctx['path'],isolation_level=None);con.row_factory=sqlite3.Row;con.execute('PRAGMA foreign_keys=ON')
    tick(con,day);cfg={'sender':'sender@example.test','base_url':'https://example.test/'}; messages=[]
    def fail(_): raise OSError('fictional provider failure')
    assert dispatch(con,day,cfg,fail)['failed']==1
    assert con.execute('SELECT delivery_state FROM notification_outbox').fetchone()[0]=='failed'
    assert dispatch(con,day,cfg,messages.append)['sent']==1
    assert 'SMTP fictional' in messages[0].get_content() and 'https://example.test/central?area=' in messages[0].get_content()
    assert [x[0] for x in con.execute('SELECT result FROM notification_attempts ORDER BY rowid')]==['captured','failed','sent']
    assert dispatch(con,day,cfg,messages.append)['sent']==0 and len(messages)==1
    con.close()

def test_daily_snapshot_includes_temperature_and_corrective_action(ctx):
    from datetime import timedelta
    from server.management_reports import make_report
    c=ctx['client'];a=ctx['admin'];t=ctx['tokens'];now=datetime.now(timezone.utc)
    eq=create_equipment(c,'bistro-foh',a,ctx['second_admin'],{'name':'Report fictional fridge','min_c':0,'max_c':5}).json['id']
    record=c.post(P+'/records',headers=headers(t['staff']),json={'activity':'temperature','data':{'equipment_id':eq,'temperature_c':8},'corrective_action':'Fictional exception action'})
    assert record.status_code==201
    con=sqlite3.connect(ctx['path'],isolation_level=None);con.row_factory=sqlite3.Row
    report=make_report(con,now.astimezone(ZoneInfo('Europe/London')).date(),now+timedelta(seconds=5));con.close()
    area=next(x for x in report['areas'] if x['area']=='bistro-foh')
    assert len(report['areas'])==4 and len(area['temperature_exceptions'])==1
    assert area['temperature_exceptions'][0]['corrective_action']=='Fictional exception action'
    assert any(x['action']=='Fictional exception action' for x in area['corrective_actions'])

def test_daily_email_is_generated_from_snapshot_without_sending(ctx):
    from server.management_reports import tick
    from server.notification_delivery import render_message
    asof=datetime(2026,6,15,17,0,tzinfo=timezone.utc)
    con=sqlite3.connect(ctx['path'],isolation_level=None);con.row_factory=sqlite3.Row;tick(con,asof)
    row=con.execute("SELECT * FROM notification_outbox WHERE kind='daily_report'").fetchone()
    msg=render_message(con,row,{'sender':'sender@example.test','base_url':'https://example.test/'})
    text=msg.get_content();assert all(a in text for a in ['bistro-foh','bistro-boh','deli','creamery'])
    assert 'Incidents not closed: 0' in text and 'https://example.test/central?' in text
    assert msg['To']=='admin@example.test'
    con.close()

def test_owner_audit_and_completed_task_survives_later_deactivation(ctx):
    from datetime import timedelta
    from server.management_reports import make_report
    c=ctx['client'];a=ctx['admin'];t=ctx['tokens'];instant=datetime.now(timezone.utc)
    task=c.post(P+'/tasks',headers=headers(a),json={'title':'Keep completed task','category':'opening','recurrence':'daily','deadline':'10:30'}).json['id']
    assert c.post(P+f'/tasks/{task}/complete',headers=headers(t['staff']),json={'passed':True}).status_code==201
    assert c.post(P+f'/tasks/{task}/edit',headers=headers(a),json={'active':False,'title':'Renamed later'}).status_code==204
    con=sqlite3.connect(ctx['path'],isolation_level=None);con.row_factory=sqlite3.Row
    r=make_report(con,instant.astimezone(ZoneInfo('Europe/London')).date(),instant+timedelta(seconds=5));con.close()
    item=next(x for x in r['areas'] if x['area']=='bistro-foh')['tasks'][0]
    assert item['title']=='Keep completed task' and item['status']=='COMPLETE' and r['summary']['COMPLETE']==1
    assert c.get('/api/audit',headers=headers(a)).status_code==200
    assert c.get('/api/audit',headers=headers(t['staff'])).status_code==403
    assert c.get('/api/audit',headers=headers(t['manager'])).status_code==403

def test_today_uses_original_task_snapshot_after_edit_or_deactivation(ctx):
    c=ctx['client'];a=ctx['admin'];t=ctx['tokens']
    task=c.post(P+'/tasks',headers=headers(a),json={'title':'Original task','category':'opening','recurrence':'daily','deadline':'10:30'}).json['id']
    assert c.post(P+f'/tasks/{task}/complete',headers=headers(t['staff']),json={'passed':True}).status_code==201
    assert c.post(P+f'/tasks/{task}/edit',headers=headers(a),json={'title':'New task','deadline':'11:30','active':False}).status_code==204
    shown=next(x for x in c.get(P+'/tasks/today',headers=headers(a)).json if x['id']==task)
    assert shown['title']=='Original task' and shown['deadline']=='10:30' and shown['status']=='COMPLETE'
