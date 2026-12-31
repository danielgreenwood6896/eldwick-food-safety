"""Job 3D: synthetic, isolated acceptance of added work."""
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
from server.tests.test_backend import ctx, headers
from server.backup import copy_verified

P='/api/areas/bistro-foh'

def test_incident_history_area_permissions_and_snapshot(ctx):
    from server.management_reports import make_report
    c=ctx['client']; t=ctx['tokens']; a=ctx['admin']
    data={'category':'Fictional incident','description':'Synthetic test issue','affected':'Test food','corrective_action':'Quarantined','responsible_id':ctx['users']['manager']}
    assert c.post(P+'/incidents',headers=headers(t['eho']),json=data).status_code==403
    assert c.post('/api/areas/creamery/incidents',headers=headers(t['staff']),json=data).status_code==403
    r=c.post(P+'/incidents',headers=headers(t['staff']),json=data);assert r.status_code==201
    ident=r.json['id']; path=P+'/incidents/'+ident+'/events'
    assert c.post(path,headers=headers(t['staff']),json={'status':'CLOSED','note':'No'}).status_code==403
    assert c.post(path,headers=headers(t['eho']),json={'status':'CLOSED','note':'No'}).status_code==403
    assert c.post('/api/areas/creamery/incidents/'+ident+'/events',headers=headers(t['manager']),json={'status':'RESOLVED','note':'No'}).status_code==403
    assert c.post(path,headers=headers(t['manager']),json={'status':'CLOSED','note':'Too early'}).status_code==409
    assert c.post(path,headers=headers(t['manager']),json={'status':'UNDER INVESTIGATION','note':'Checking'}).status_code==201
    con=sqlite3.connect(ctx['path'],isolation_level=None);con.row_factory=sqlite3.Row
    instant=datetime.now(timezone.utc)+timedelta(seconds=1);day=instant.astimezone(ZoneInfo('Europe/London')).date()
    first=make_report(con,day,instant); row=next(x for x in first['areas'] if x['area']=='bistro-foh')
    assert len(row['unresolved_incidents'])==1 and row['unresolved_incidents'][0]['status']=='UNDER INVESTIGATION'
    assert c.post(path,headers=headers(t['manager']),json={'status':'RESOLVED','note':'Corrected'}).status_code==201
    assert c.post(path,headers=headers(t['manager']),json={'status':'CLOSED','note':'Verified'}).status_code==201
    assert c.post(path,headers=headers(t['manager']),json={'status':'OPEN','note':'Cannot reopen'}).status_code==409
    history=c.get(P+'/incidents',headers=headers(t['eho'])).json[0]
    assert history['status']=='CLOSED' and history['closed_by']=='Synthetic manager' and len(history['history'])==4
    assert len(row['unresolved_incidents'])==1  # prior in-memory report unchanged
    after=make_report(con,day,datetime.now(timezone.utc)+timedelta(seconds=2))
    assert next(x for x in after['areas'] if x['area']=='bistro-foh')['unresolved_incidents']==[]
    with pytest.raises(sqlite3.IntegrityError):con.execute('DELETE FROM incident_events')
    with pytest.raises(sqlite3.IntegrityError):con.execute('UPDATE incidents SET description="altered"')
    con.close()

def test_backup_restore_private_fictional_database(ctx,tmp_path):
    c=ctx['client'];t=ctx['tokens']
    rec=c.post(P+'/records',headers=headers(t['staff']),json={'activity':'cleaning','data':{'description':'Fictional backed-up event','passed':True}})
    assert rec.status_code==201
    backup=tmp_path/'backup.sqlite';restore=tmp_path/'restored.sqlite'
    info=copy_verified(ctx['path'],backup);assert info['integrity']=='ok' and info['completed_at_utc'].endswith('Z')
    assert backup.stat().st_mode & 0o777==0o600
    result=copy_verified(backup,restore);assert result['integrity']=='ok'
    con=sqlite3.connect(restore);row=con.execute('SELECT data,display_name FROM records WHERE id=?',(rec.json['id'],)).fetchone();con.close()
    assert 'Fictional backed-up event' in row[0] and row[1]=='Synthetic staff'
    with pytest.raises(FileExistsError):copy_verified(ctx['path'],backup)
    with pytest.raises(ValueError):copy_verified(ctx['path'],'server/unsafe-backup.sqlite')

def test_critical_checklist_proposals_independent_approval_and_rejection(ctx):
    from server.tests.test_backend import question
    c=ctx['client']; a=ctx['admin']; t=ctx['tokens']; endpoint=P+'/checklists/opening'
    q=question('Fictional critical question')
    r=c.post(endpoint,headers=headers(t['manager']),json={'base_version':0,'change':'Initial limit','questions':[q]});assert r.status_code==202
    ident=r.json['id'];decision=P+'/checklist-proposals/'+ident+'/decision'
    assert c.get(endpoint,headers=headers(t['staff'])).json==[]
    assert c.post(decision,headers=headers(t['manager']),json={'decision':'approved','note':'Self approval'}).status_code==403
    assert c.post(P+'/checklist-proposals/'+ident+'/submit',headers=headers(t['manager']),json={}).status_code==200
    assert c.post(decision,headers=headers(t['eho']),json={'decision':'approved','note':'Inspector'}).status_code==403
    assert c.post(decision,headers=headers(a),json={'decision':'approved','note':'Independent check'}).status_code==201
    original=c.get(endpoint,headers=headers(a)).json[0];assert original['version']==1 and original['questions'][0]['max']==5
    q['max']=7
    r=c.post(endpoint,headers=headers(t['manager']),json={'base_version':1,'change':'Increase limit','questions':[q]});assert r.status_code==202
    assert c.get(endpoint,headers=headers(t['staff'])).json[0]['questions'][0]['max']==5
    assert c.post(P+'/checklist-proposals/'+r.json['id']+'/submit',headers=headers(t['manager']),json={}).status_code==200
    d=P+'/checklist-proposals/'+r.json['id']+'/decision'
    assert c.post(d,headers=headers(a),json={'decision':'rejected','note':'Not safe'}).status_code==201
    assert c.post(d,headers=headers(a),json={'decision':'approved','note':'Retry'}).status_code==409
    assert c.get(endpoint,headers=headers(a)).json[0]['questions'][0]['max']==5
    r=c.post(endpoint,headers=headers(t['manager']),json={'base_version':1,'change':'New proposal','questions':[q]});assert r.status_code==202
    assert c.post(P+'/checklist-proposals/'+r.json['id']+'/submit',headers=headers(t['manager']),json={}).status_code==200
    d=P+'/checklist-proposals/'+r.json['id']+'/decision'
    assert c.post(d,headers=headers(a),json={'decision':'approved','note':'Reviewed'}).json['version']==2
    versions=c.get(endpoint,headers=headers(t['eho'])).json
    assert versions[0]['questions'][0]['max']==7 and versions[1]['questions'][0]['max']==5
    assert c.get(P+'/checklist-proposals',headers=headers(t['staff'])).status_code==403
    assert c.get('/api/areas/creamery/checklist-proposals',headers=headers(t['manager'])).status_code==403

def test_independent_scheduler_log_and_idempotency(ctx):
    from server.job3d_runner import run_once
    c=ctx['client'];a=ctx['admin']
    c.post(P+'/tasks',headers=headers(a),json={'title':'Fictional morning','category':'opening','recurrence':'daily','deadline':'09:30'})
    c.post(P+'/tasks',headers=headers(a),json={'title':'Fictional afternoon','category':'afternoon','recurrence':'daily','deadline':'14:30'})
    con=sqlite3.connect(ctx['path'],isolation_level=None);con.row_factory=sqlite3.Row
    t10=datetime(2026,6,15,9,0,tzinfo=timezone.utc);t15=datetime(2026,6,15,14,0,tzinfo=timezone.utc);t18=datetime(2026,6,15,17,0,tzinfo=timezone.utc)
    assert run_once(con,t10)['captured']==1
    assert run_once(con,t10)['captured']==0
    assert run_once(con,t15)['captured']==1
    assert run_once(con,t18)['report_created'] is True
    assert run_once(con,t18)['report_created'] is False
    assert con.execute('SELECT COUNT(*) FROM scheduler_runs WHERE result="success"').fetchone()[0]==5
    assert con.execute('SELECT COUNT(*) FROM daily_report_snapshots').fetchone()[0]==1
    with pytest.raises(sqlite3.IntegrityError):con.execute('DELETE FROM scheduler_runs')
    con.close()
