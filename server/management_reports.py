"""Development-only UK scheduler, captured outbox and immutable report snapshots.

No real email provider is configured or invoked. Run tick() using a private process.
"""
import json
import re
from datetime import datetime, timezone
from flask import Blueprint, g, jsonify, request
from .core import AREAS, audit, auth, can_area, db, dump, fail, uid
from .operations import allowed, body, due, get_latest, bounds
from .incidents import incident_view
from .schedules import UK, deadline_instant, is_closed, serial_task, task_due

management_reports=Blueprint('management_reports',__name__)

def stamp(dt): return dt.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def wall(s): return isinstance(s,str) and re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',s) is not None

def rule(conn,area):
    row=conn.execute('SELECT * FROM notification_rules WHERE area_id=?',(area,)).fetchone()
    return dict(row) if row else {'area_id':area,'enabled':1,'morning_time':'10:00','afternoon_time':'15:00','extra_recipients':'[]'}

def recipients(conn,area,r,asof):
    result={u['id']:u for u in conn.execute("SELECT u.* FROM users u JOIN user_areas a ON a.user_id=u.id WHERE u.role='manager' AND u.active=1 AND a.area_id=?",(area,)) if not u['expires_at'] or u['expires_at']>stamp(asof)}
    for ident in json.loads(r['extra_recipients']):
        u=conn.execute("SELECT * FROM users WHERE id=? AND active=1 AND role IN ('admin','manager')",(ident,)).fetchone()
        if u and can_area(conn,u,area) and (not u['expires_at'] or u['expires_at']>stamp(asof)): result[u['id']]=u
    return list(result.values())

def create_outbox(conn,key,kind,area,user,trigger,asof,payload):
    ident=uid(); cursor=conn.execute('INSERT OR IGNORE INTO notification_outbox(id,unique_key,kind,area_id,recipient_id,recipient_email,trigger_at,created_at,payload) VALUES(?,?,?,?,?,?,?,?,?)',(ident,key,kind,area,user['id'],user['email'],stamp(trigger),stamp(asof),dump(payload)))
    if cursor.rowcount:
        conn.execute('INSERT INTO notification_attempts(id,notification_id,attempted_at,result,detail) VALUES(?,?,?,?,?)',(uid(),ident,stamp(asof),'captured','Development outbox; no external email was sent'))
        return 1
    return 0

def overdue_tasks(conn,area,day,category,asof):
    result=[]
    for row in conn.execute('SELECT * FROM scheduled_tasks WHERE area_id=? AND category=? AND active=1 AND mandatory=1 ORDER BY sort_order,title',(area,category)):
        if not task_due(row,day): continue
        if conn.execute('SELECT 1 FROM task_completions t JOIN records r ON r.id=t.record_id WHERE t.task_id=? AND t.scheduled_for=? AND r.submitted_at<=?',(row['id'],day.isoformat(),stamp(asof))).fetchone(): continue
        assigned=conn.execute('SELECT display_name FROM users WHERE id=?',(row['assigned_user_id'],)).fetchone() if row['assigned_user_id'] else None
        result.append({'id':row['id'],'title':row['title'],'responsible':assigned[0] if assigned else row['assigned_role'] or 'Unassigned','deadline':row['deadline'],'status':'INCOMPLETE','link':'/central?area='+area+'&task='+row['id']})
    if category=='opening':
        version=get_latest(conn,area,'opening'); start,end=bounds(day.isoformat(),day.isoformat())
        if version and any(due(q,day) for q in json.loads(version['questions'])) and not conn.execute("SELECT 1 FROM records WHERE area_id=? AND activity='opening' AND checklist_version_id=? AND submitted_at>=? AND submitted_at<? AND submitted_at<=?",(area,version['id'],start,end,stamp(asof))).fetchone():
            result.append({'id':version['id'],'title':'Opening checklist (version '+str(version['version'])+')','responsible':'Unassigned','deadline':None,'status':'INCOMPLETE','link':'/central?area='+area+'&checklist=opening'})
    return result

def snapshot_area(conn,area,day,asof):
    closed=is_closed(conn,area,day); start,end=bounds(day.isoformat(),day.isoformat()); cutoff=stamp(asof)
    records=conn.execute('SELECT * FROM records WHERE area_id=? AND submitted_at>=? AND submitted_at<? AND submitted_at<=? ORDER BY submitted_at',(area,start,end,cutoff)).fetchall()
    completed={r['id']:r for r in records};tasks=[]
    for row in conn.execute('SELECT * FROM scheduled_tasks WHERE area_id=? ORDER BY sort_order,title',(area,)):
        completion=conn.execute('SELECT record_id FROM task_completions WHERE task_id=? AND scheduled_for=?',(row['id'],day.isoformat())).fetchone()
        rec=completed.get(completion['record_id']) if completion else None
        if not rec and not task_due(row,day):continue
        details=json.loads(rec['data']) if rec else None
        task=serial_task(row);original=details['task_snapshot'] if details else task
        deadline=deadline_instant(day,original['deadline'])
        if closed: status='CLOSED'
        elif rec: status='COMPLETE'
        elif task['deadline'] and deadline is None: status='TIME_UNAVAILABLE'
        elif deadline and asof>=deadline: status='OVERDUE'
        else: status='INCOMPLETE'
        late=bool(rec and deadline and datetime.fromisoformat(rec['submitted_at'].replace('Z','+00:00'))>deadline)
        tasks.append({'id':row['id'],'title':original['title'],'category':original['category'],'deadline':original['deadline'],'status':status,'late':late,'record_id':rec['id'] if rec else None})
    categories={}
    for category in ('opening','afternoon','closing'):
        states=[x['status'] for x in tasks if x['category']==category]
        # Existing opening/closing checklist submissions are independent of scheduled tasks.
        if category in ('opening','closing'):
            latest=get_latest(conn,area,category)
            if latest and any(due(q,day) for q in json.loads(latest['questions'])):
                states.append('COMPLETE' if any(r['activity']==category and r['checklist_version_id']==latest['id'] for r in records) else 'INCOMPLETE')
        categories[category]='CLOSED' if closed else 'OVERDUE' if 'OVERDUE' in states else 'INCOMPLETE' if ('INCOMPLETE' in states or 'TIME_UNAVAILABLE' in states) else 'COMPLETE' if states else 'NOT APPLICABLE'
    exceptions=[{'id':r['id'],'submitted_at':r['submitted_at'],'description':json.loads(r['data']),'corrective_action':r['corrective_action']} for r in records if r['activity']=='temperature' and r['passed']==0]
    corrections=[{'record_id':r['id'],'activity':r['activity'],'submitted_at':r['submitted_at'],'action':r['corrective_action']} for r in records if r['corrective_action']]
    escalations=[{'kind':r['kind'],'recipient':r['recipient_email'],'trigger_at':r['trigger_at'],'state':r['delivery_state']} for r in conn.execute('SELECT * FROM notification_outbox WHERE area_id=? AND created_at>=? AND created_at<? AND created_at<=? ORDER BY created_at',(area,start,end,cutoff))]
    incidents=[]
    for item in conn.execute('SELECT * FROM incidents WHERE area_id=? AND reported_at<=? ORDER BY reported_at,id',(area,cutoff)).fetchall():
        state=incident_view(conn,item,cutoff)
        if state and state['status']!='CLOSED': incidents.append(state)
    return {'area':area,'closed':closed,'categories':categories,'tasks':tasks,'temperature_exceptions':exceptions,'corrective_actions':corrections,'unresolved_incidents':incidents,'escalations':escalations}

def make_report(conn,day,asof):
    areas=[snapshot_area(conn,a,day,asof) for a,_ in AREAS]
    statuses=[t['status'] for a in areas for t in a['tasks']]
    summary={k:statuses.count(k) for k in ('COMPLETE','INCOMPLETE','OVERDUE','CLOSED','TIME_UNAVAILABLE')}
    summary['LATE']=sum(1 for a in areas for t in a['tasks'] if t['late'])
    return {'report_day':day.isoformat(),'generated_at':stamp(asof),'source_period':'UK local calendar day through generation time','areas':areas,'summary':summary, 'limitations':['Task definitions are snapshotted at generation; configuration changes before generation cannot be reconstructed.']}

def tick(conn,asof):
    if asof.tzinfo is None: raise ValueError('A timezone-aware instant is required')
    asof=asof.astimezone(timezone.utc); local=asof.astimezone(UK); day=local.date(); created=0; report_created=False
    conn.execute('BEGIN IMMEDIATE')
    try:
        for area,_ in AREAS:
            from .schedules import sync_task_occurrences
            sync_task_occurrences(conn,area,day)
            r=rule(conn,area)
            if not r['enabled'] or is_closed(conn,area,day):continue
            for kind,category,key in [('morning','opening','morning_time'),('afternoon','afternoon','afternoon_time')]:
                trigger=deadline_instant(day,r[key])
                if not trigger or asof<trigger:continue
                tasks=overdue_tasks(conn,area,day,category,asof)
                if not tasks:continue
                for user in recipients(conn,area,r,asof):
                    unique=f'{day.isoformat()}:{area}:{kind}:{user["id"]}'
                    created+=create_outbox(conn,unique,kind,area,user,trigger,asof,{'area':area,'tasks':tasks,'scheduled_for':day.isoformat()})
        setting=conn.execute('SELECT report_time FROM daily_report_settings WHERE id=1').fetchone()[0]
        report_at=deadline_instant(day,setting)
        if report_at and asof>=report_at and not conn.execute('SELECT 1 FROM daily_report_snapshots WHERE report_day=?',(day.isoformat(),)).fetchone():
            report=make_report(conn,day,asof); ident=uid();conn.execute('INSERT INTO daily_report_snapshots(id,report_day,generated_at,payload) VALUES(?,?,?,?)',(ident,day.isoformat(),stamp(asof),dump(report))); report_created=True
            for user in conn.execute("SELECT * FROM users WHERE role='admin' AND active=1"):
                created+=create_outbox(conn,f'{day.isoformat()}:daily:{user["id"]}','daily_report',None,user,report_at,asof,{'report_id':ident,'report_day':day.isoformat(),'link':'/central?area=bistro-foh&view=daily-reports'})
        conn.commit();return {'captured':created,'report_created':report_created}
    except Exception: conn.rollback();raise

@management_reports.route('/areas/<area>/notification-rules',methods=['GET','POST'])
@auth
def notification_rules(area):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    conn=db();r=rule(conn,area)
    if request.method=='GET': return jsonify({**r,'enabled':bool(r['enabled']),'extra_recipients':json.loads(r['extra_recipients'])})
    d=body();enabled=d.get('enabled');morning=d.get('morning_time');afternoon=d.get('afternoon_time');extra=d.get('extra_recipients')
    if set(d)!={'enabled','morning_time','afternoon_time','extra_recipients'} or not isinstance(enabled,bool) or not wall(morning) or not wall(afternoon) or not isinstance(extra,list) or any(not isinstance(x,str) for x in extra) or len(set(extra))!=len(extra): return fail('Invalid rules')
    if g.user['role']!='admin' and extra!=json.loads(r['extra_recipients']): return fail('Only the owner may change extra recipients',403)
    for ident in extra:
        u=conn.execute("SELECT * FROM users WHERE id=? AND active=1 AND role IN ('admin','manager')",(ident,)).fetchone()
        if not u or not can_area(conn,u,area):return fail('Recipient not authorised for area')
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO notification_rules(area_id,enabled,morning_time,afternoon_time,extra_recipients) VALUES(?,?,?,?,?) ON CONFLICT(area_id) DO UPDATE SET enabled=excluded.enabled,morning_time=excluded.morning_time,afternoon_time=excluded.afternoon_time,extra_recipients=excluded.extra_recipients',(area,int(enabled),morning,afternoon,dump(extra)));audit(conn,g.user['id'],'notification_rules_edited',area,area,d);conn.commit()
    except Exception: conn.rollback();raise
    return ('',204)

@management_reports.get('/areas/<area>/notification-outbox')
@auth
def outbox(area):
    if not allowed(area,manage=True):return fail('Forbidden',403)
    return jsonify([{**dict(r),'payload':json.loads(r['payload'])} for r in db().execute('SELECT * FROM notification_outbox WHERE area_id=? ORDER BY created_at DESC LIMIT 500',(area,))])

@management_reports.route('/daily-report-settings',methods=['GET','POST'])
@auth
def report_settings():
    if g.user['role']!='admin':return fail('Forbidden',403)
    conn=db()
    if request.method=='GET':return jsonify({'report_time':conn.execute('SELECT report_time FROM daily_report_settings WHERE id=1').fetchone()[0]})
    d=body();value=d.get('report_time')
    if set(d)!={'report_time'} or not wall(value):return fail('Invalid report time')
    conn.execute('BEGIN IMMEDIATE')
    try:conn.execute('UPDATE daily_report_settings SET report_time=? WHERE id=1',(value,));audit(conn,g.user['id'],'daily_report_time_edited','daily-report-settings',detail=d);conn.commit()
    except Exception:conn.rollback();raise
    return ('',204)

@management_reports.post('/jobs/run')
@auth
def run_jobs():
    if g.user['role']!='admin': return fail('Forbidden',403)
    return jsonify(tick(db(),datetime.now(timezone.utc)))

@management_reports.get('/daily-reports')
@auth
def daily_reports():
    if g.user['role'] not in ('admin','manager'):return fail('Forbidden',403)
    area=request.args.get('area')
    if g.user['role']=='manager' and (not area or not can_area(db(),g.user,area)):return fail('Forbidden',403)
    if area and not can_area(db(),g.user,area):return fail('Forbidden',403)
    reports=[]
    for row in db().execute('SELECT * FROM daily_report_snapshots ORDER BY report_day DESC LIMIT 366'):
        report=json.loads(row['payload'])
        if area:report['areas']=[a for a in report['areas'] if a['area']==area]
        reports.append({'id':row['id'],**report})
    return jsonify(reports)

@management_reports.get('/audit')
@auth
def all_audit():
    if g.user['role']!='admin': return fail('Forbidden',403)
    return jsonify([dict(r) for r in db().execute('SELECT * FROM audit ORDER BY id DESC LIMIT 500')])
