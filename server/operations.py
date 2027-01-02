"""Area-scoped experimental operations. All permissions are checked server-side."""
import base64
import binascii
import json
import math
import re
import sqlite3
from io import BytesIO
from PIL import Image, UnidentifiedImageError
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from flask import Blueprint, g, jsonify, request
from .core import audit, auth, can_area, db, dump, fail, now, uid

operations=Blueprint('operations',__name__)
UK=ZoneInfo('Europe/London')

def body():
    value=request.get_json(silent=True)
    return value if isinstance(value,dict) else {}

def allowed(area, write=False, manage=False):
    if not can_area(db(),g.user,area): return False
    if manage: return g.user['role'] in ('admin','manager')
    if write: return g.user['role'] in ('admin','manager','staff')
    return True

def capture_exception_alert(conn,area,record_id,activity,actor_name,submitted_at,data,action):
    """Capture a manager alert in the same transaction as a failed record."""
    exception=data.get('exception') if isinstance(data,dict) else None
    if not isinstance(exception,dict):
        exception={}
    problem=exception.get('problem') or data.get('problem') or data.get('description') or 'Failed check'
    payload={
        'record_id':record_id,
        'activity':activity,
        'reported_by':actor_name,
        'submitted_at':submitted_at,
        'equipment':data.get('equipment_name_at_reading'),
        'temperature_c':data.get('temperature_c'),
        'limits':data.get('limits_at_reading'),
        'problem':problem,
        'corrective_action':action,
        'follow_up':exception.get('follow_up') or data.get('follow_up'),
        'follow_up_status':exception.get('follow_up_status') or data.get('follow_up_status') or 'not recorded',
        'link':'/central?area='+area,
    }
    recipients=conn.execute(
        "SELECT DISTINCT u.* FROM users u LEFT JOIN user_areas a ON a.user_id=u.id WHERE u.active=1 AND (u.expires_at IS NULL OR u.expires_at>?) AND (u.role='admin' OR (u.role='manager' AND a.area_id=?))",
        (submitted_at,area),
    ).fetchall()
    for recipient in recipients:
        notification_id=uid()
        cursor=conn.execute(
            'INSERT OR IGNORE INTO notification_outbox(id,unique_key,kind,area_id,recipient_id,recipient_email,trigger_at,created_at,payload) VALUES(?,?,?,?,?,?,?,?,?)',
            (notification_id,'urgent_exception:'+record_id+':'+recipient['id'],'urgent_exception',area,recipient['id'],recipient['email'],submitted_at,submitted_at,dump(payload)),
        )
        if cursor.rowcount:
            conn.execute(
                'INSERT INTO notification_attempts(id,notification_id,attempted_at,result,detail) VALUES(?,?,?,?,?)',
                (uid(),notification_id,submitted_at,'captured','Immediate exception alert captured; delivery remains explicitly configured'),
            )

def number(v): return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def string(v,maximum=1000): return isinstance(v,str) and 0<len(v.strip())<=maximum

def get_latest(conn,area,kind):
    return conn.execute('SELECT * FROM checklist_versions WHERE area_id=? AND kind=? ORDER BY version DESC LIMIT 1',(area,kind)).fetchone()

def serialize_version(row):
    d=dict(row); d['questions']=json.loads(d['questions']); return d

def valid_questions(items):
    if not isinstance(items,list) or not 1<=len(items)<=100: return False
    seen=set()
    for q in items:
        if not isinstance(q,dict) or set(q)-{'id','text','instructions','recurrence','active','mandatory','temperature','note','photo','min','max','safety_critical','temperature_period'} or not string(q.get('id'),100) or q['id'] in seen or not string(q.get('text'),500): return False
        seen.add(q['id'])
        if q.get('recurrence') not in ('daily','weekly','monthly'): return False
        if not all(isinstance(q.get(k),bool) for k in ('active','mandatory','temperature','note','photo')): return False
        if 'safety_critical' in q and not isinstance(q['safety_critical'],bool): return False
        if q.get('temperature_period') not in (None,'opening','closing') or (q.get('temperature_period') and q.get('temperature')): return False
        if not isinstance(q.get('instructions',''),str) or len(q.get('instructions',''))>2000: return False
        low,high=q.get('min'),q.get('max')
        if low is not None and not number(low): return False
        if high is not None and not number(high): return False
        if low is not None and high is not None and low>high: return False
    return True

def due(q,today):
    return q['active'] and (q['recurrence']=='daily' or (q['recurrence']=='weekly' and today.weekday()==0) or (q['recurrence']=='monthly' and today.day==1))

def valid_photo(value):
    if not isinstance(value,str): return False
    m=re.fullmatch(r'data:image/(png|jpeg|webp|gif);base64,([A-Za-z0-9+/=]+)',value)
    if not m: return False
    try: raw=base64.b64decode(m.group(2),validate=True)
    except (ValueError,binascii.Error): return False
    if not 1<=len(raw)<=2*1024*1024: return False
    try:
        with Image.open(BytesIO(raw)) as image:
            if image.format != {'png':'PNG','jpeg':'JPEG','webp':'WEBP','gif':'GIF'}[m.group(1)]: return False
            if image.width*image.height>20_000_000: return False
            image.verify()
        return True
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return False

def valid_diary_exception(value):
    return (
        isinstance(value,dict)
        and set(value)=={'problem','affected','follow_up','follow_up_status'}
        and string(value.get('problem'),2000)
        and string(value.get('affected'),1000)
        and string(value.get('follow_up'),2000)
        and value.get('follow_up_status') in ('completed','outstanding')
    )

def required_daily_readings(frequency):
    """Interpret only explicit daily counts; never guess from an arbitrary frequency label."""
    if not isinstance(frequency,str): return None
    value=' '.join(frequency.lower().replace('-', ' ').split())
    if value in ('daily','once daily','once per day','once a day'): return 1
    if value in ('twice daily','twice per day','twice a day'): return 2
    match=re.fullmatch(r'([1-9][0-9]?)\s*(?:times?\s*)?(?:per|a)\s*day',value)
    if match: return int(match.group(1))
    match=re.fullmatch(r'([1-9][0-9]?)\s*(?:times?\s*)?daily',value)
    if match: return int(match.group(1))
    return None

def diary_signoff_blockers(conn,day):
    start,end=bounds(day.isoformat(),day.isoformat())
    blockers=[]
    for kind in ('opening','closing'):
        rows=conn.execute(
            "SELECT passed,data FROM records WHERE area_id='deli' AND activity=? AND submitted_at>=? AND submitted_at<? ORDER BY submitted_at",
            (kind,start,end),
        ).fetchall()
        if not rows:
            blockers.append(f'{kind.title()} checks not recorded')
        else:
            for row in rows:
                if row['passed']: continue
                exception=json.loads(row['data']).get('exception')
                if not isinstance(exception,dict) or exception.get('follow_up_status')!='completed':
                    blockers.append(f'{kind.title()} checks have an unresolved failed result')
                    break
    equipment=conn.execute(
        'SELECT id,name,min_c,max_c,monitoring_frequency FROM equipment WHERE area_id=? AND active=1 AND (min_c IS NOT NULL OR max_c IS NOT NULL) ORDER BY name',
        ('deli',),
    ).fetchall()
    for item in equipment:
        needed=required_daily_readings(item['monitoring_frequency'])
        if needed is None:
            blockers.append(f'{item["name"]}: monitoring frequency is missing or not an explicit daily count')
            continue
        rows=conn.execute(
            "SELECT passed,data FROM records WHERE area_id='deli' AND activity='temperature' AND equipment_id=? AND submitted_at>=? AND submitted_at<? ORDER BY submitted_at",
            (item['id'],start,end),
        ).fetchall()
        if len(rows)<needed:
            blockers.append(f'{item["name"]}: {len(rows)} of {needed} required daily readings recorded')
        for row in rows:
            if not row['passed']:
                exception=json.loads(row['data']).get('exception')
                if not isinstance(exception,dict) or exception.get('follow_up_status')!='completed':
                    blockers.append(f'{item["name"]}: a temperature exception remains unresolved')
    from .schedules import task_due
    for task in conn.execute("SELECT * FROM scheduled_tasks WHERE area_id='deli' AND active=1 AND mandatory=1 ORDER BY title"):
        if not task_due(task,day): continue
        completion=conn.execute(
                'SELECT r.passed,r.data FROM task_completions c JOIN records r ON r.id=c.record_id WHERE c.task_id=? AND c.scheduled_for=? AND r.submitted_at>=? AND r.submitted_at<?',
                (task['id'],day.isoformat(),start,end),
        ).fetchone()
        if completion is None: blockers.append(f'{task["title"]}: mandatory task not completed')
        elif not completion['passed']:
            exception=json.loads(completion['data']).get('exception')
            if not isinstance(exception,dict) or exception.get('follow_up_status')!='completed':
                blockers.append(f'{task["title"]}: mandatory task has an unresolved failed result')
    for row in conn.execute(
        "SELECT activity,passed,data FROM records WHERE area_id='deli' AND submitted_at>=? AND submitted_at<? AND activity IN ('opening','closing','diary_problem','task')",
        (start,end),
    ):
        data=json.loads(row['data'])
        if row['activity']=='diary_problem' and data.get('follow_up_status')=='outstanding':
            blockers.append('A reported problem has outstanding follow-up')
        elif row['activity']=='task' and not row['passed']:
            exception=data.get('exception')
            if not isinstance(exception,dict) or exception.get('follow_up_status')!='completed':
                blockers.append('A scheduled task has an unresolved failed result')
    for row in conn.execute(
        "SELECT i.id FROM incidents i JOIN incident_events e ON e.incident_id=i.id WHERE i.area_id='deli' AND e.id=(SELECT MAX(e2.id) FROM incident_events e2 WHERE e2.incident_id=i.id) AND e.status NOT IN ('RESOLVED','CLOSED')",
    ):
        blockers.append('An incident remains unresolved')
    return list(dict.fromkeys(blockers))

@operations.get('/areas/<area>/equipment')
@auth
def get_equipment(area):
    if not allowed(area): return fail('Forbidden',403)
    return jsonify([dict(r) for r in db().execute('SELECT * FROM equipment WHERE area_id=? ORDER BY name',(area,))])

@operations.get('/areas/<area>/equipment/<ident>/latest-temperature')
@auth
def latest_equipment_temperature(area,ident):
    if not allowed(area): return fail('Forbidden',403)
    conn=db()
    equipment=conn.execute('SELECT 1 FROM equipment WHERE id=? AND area_id=? AND active=1',(ident,area)).fetchone()
    if not equipment: return fail('Equipment not found',404)
    rows=conn.execute(
        "SELECT data FROM records WHERE area_id=? AND activity='temperature' AND equipment_id=? ORDER BY submitted_at DESC,id DESC",
        (area,ident),
    )
    for row in rows:
        try: data=json.loads(row['data'])
        except (TypeError,ValueError): continue
        value=data.get('temperature_c') if isinstance(data,dict) else None
        if number(value): return jsonify({'temperature_c':value})
    return jsonify({'temperature_c':None})

@operations.get('/areas/bistro-boh/temperature-slots')
@auth
def bistro_boh_temperature_slots():
    if not allowed('bistro-boh'):
        return fail('Forbidden',403)
    rows=db().execute(
        'SELECT s.*,e.name AS equipment_name,e.category,e.min_c,e.max_c,e.active,e.config_version_id '
        'FROM bistro_boh_temperature_slots s LEFT JOIN equipment e ON e.id=s.equipment_id '
        'ORDER BY CASE s.slot_type WHEN \'fridge\' THEN 0 ELSE 1 END,s.slot_id'
    ).fetchall()
    return jsonify([dict(row) for row in rows])

@operations.post('/areas/bistro-boh/temperature-slots/<slot_id>')
@auth
def configure_bistro_boh_temperature_slot(slot_id):
    if not allowed('bistro-boh',manage=True):
        return fail('Forbidden',403)
    data=body()
    if set(data)!={'label','equipment_id','confirmed','reason'} or not string(data.get('label'),200) or not isinstance(data.get('confirmed'),bool) or not string(data.get('reason'),2000):
        return fail('A label, equipment choice, confirmation, and reason are required')
    if data['equipment_id'] is not None and not isinstance(data['equipment_id'],str):
        return fail('Invalid equipment selection')
    conn=db(); conn.execute('BEGIN IMMEDIATE')
    try:
        slot=conn.execute('SELECT * FROM bistro_boh_temperature_slots WHERE slot_id=?',(slot_id,)).fetchone()
        if not slot:
            conn.rollback();return fail('Temperature row not found',404)
        equipment=None
        if data['equipment_id'] is not None:
            equipment=conn.execute('SELECT * FROM equipment WHERE id=? AND area_id=?',(data['equipment_id'],'bistro-boh')).fetchone()
            if not equipment or not equipment['active'] or equipment['config_version_id'] is None:
                conn.rollback();return fail('Choose active equipment with an approved configuration',409)
            category=(equipment['category'] or '').lower()
            if slot['slot_type']=='fridge' and not any(word in category for word in ('fridge','chiller','cooler')):
                conn.rollback();return fail('Choose configured fridge equipment for this row')
            if slot['slot_type']=='freezer' and 'freezer' not in category:
                conn.rollback();return fail('Choose configured freezer equipment for this row')
            if data['confirmed'] and equipment['min_c'] is None and equipment['max_c'] is None:
                conn.rollback();return fail('Confirmed temperature rows require approved temperature limits',409)
        if data['confirmed'] and (equipment is None or 'provisional' in data['label'].lower()):
            conn.rollback();return fail('Confirm a mapped equipment unit and replace its provisional label')
        if not data['confirmed'] and 'provisional' not in data['label'].lower():
            conn.rollback();return fail('Unconfirmed row labels must be clearly marked provisional')
        duplicate=conn.execute(
            'SELECT 1 FROM bistro_boh_temperature_slots WHERE equipment_id=? AND slot_id<>?',
            (data['equipment_id'],slot_id),
        ).fetchone() if data['equipment_id'] is not None else None
        if duplicate:
            conn.rollback();return fail('That equipment is already linked to another paper row',409)
        conn.execute(
            'UPDATE bistro_boh_temperature_slots SET label=?,equipment_id=?,confirmed=?,changed_by=?,changed_at=? WHERE slot_id=?',
            (data['label'].strip(),data['equipment_id'],int(data['confirmed']),g.user['id'],now(),slot_id),
        )
        audit(conn,g.user['id'],'boh_temperature_slot_changed',slot_id,'bistro-boh',{
            'before':dict(slot),'after':{'label':data['label'].strip(),'equipment_id':data['equipment_id'],'confirmed':data['confirmed']},
            'reason':data['reason'].strip(),
        })
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback();return fail('That equipment is already linked to another paper row',409)
    except Exception:
        conn.rollback();raise
    return ('',204)

def equipment_fields(d, current=None):
    current=dict(current) if current else {}
    if set(d)-{'name','min_c','max_c','category','details','monitoring_frequency','assigned_user_id','active','change_reason'}: return None
    name=d.get('name',current.get('name')); low=d.get('min_c',current.get('min_c')); high=d.get('max_c',current.get('max_c'))
    category=d.get('category',current.get('category','Other')); details=d.get('details',current.get('details',''))
    frequency=d.get('monitoring_frequency',current.get('monitoring_frequency','')); assignee=d.get('assigned_user_id',current.get('assigned_user_id'))
    active=d.get('active',bool(current.get('active',1)))
    if not string(name,100) or not string(category,80) or not isinstance(details,str) or len(details)>2000 or not isinstance(frequency,str) or len(frequency)>100 or not isinstance(active,bool): return None
    if (low is not None and not number(low)) or (high is not None and not number(high)) or (low is not None and high is not None and low>high): return None
    if assignee is not None and not isinstance(assignee,str): return None
    return name.strip(),low,high,category.strip(),details.strip(),frequency.strip(),assignee,int(active)

def equipment_assignee_ok(conn,assignee,area):
    if assignee is None: return True
    user=conn.execute('SELECT * FROM users WHERE id=? AND active=1',(assignee,)).fetchone()
    return user is not None and user['role']!='eho' and can_area(conn,user,area)

def create_proposal(conn,area,kind,target,baseline,desired,reason,actor,base_version=0):
    ident=uid();stamp=now()
    conn.execute('INSERT INTO checklist_proposals(id,area_id,kind,base_version,questions,change_note,proposed_by,proposed_at,target_id,baseline,flow_version) VALUES(?,?,?,?,?,?,?,?,?,?,1)',(ident,area,kind,base_version,dump(desired),reason.strip(),actor,stamp,target,dump(baseline) if baseline is not None else None))
    audit(conn,actor,'proposal_drafted',ident,area,{'kind':kind,'target_id':target,'reason':reason.strip()})
    return ident

def proposal_fresh(conn,p):
    if p['kind'] in ('opening','closing'):
        v=get_latest(conn,p['area_id'],p['kind']);return (v['version'] if v else 0)==p['base_version']
    table={'equipment':'equipment','task':'scheduled_tasks'}.get(p['kind'])
    if not table:return False
    row=conn.execute('SELECT * FROM '+table+' WHERE id=? AND area_id=?',(p['target_id'],p['area_id'])).fetchone()
    return bool(row and dict(row)==json.loads(p['baseline']))

def may_approve(conn,user,area):
    return user['role']=='admin' or (user['role']=='manager' and bool(conn.execute('SELECT 1 FROM approval_grants WHERE user_id=? AND area_id=?',(user['id'],area)).fetchone()))

@operations.post('/areas/<area>/equipment')
@auth
def add_equipment(area):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    d=body();fields=equipment_fields(d);conn=db()
    if fields is None or not equipment_assignee_ok(conn,fields[6],area): return fail('Invalid equipment')
    critical=fields[1] is not None or fields[2] is not None
    if critical and not string(d.get('change_reason'),2000): return fail('Reason for safety limit required')
    ident=uid();conn.execute('BEGIN IMMEDIATE')
    try:
        initial=(fields[0],None,None,*fields[3:7],0) if critical else fields
        conn.execute('INSERT INTO equipment(id,area_id,name,min_c,max_c,category,details,monitoring_frequency,assigned_user_id,active) VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,area,*initial))
        proposal=None
        if critical:
            current=conn.execute('SELECT * FROM equipment WHERE id=?',(ident,)).fetchone()
            desired=dict(zip(('name','min_c','max_c','category','details','monitoring_frequency','assigned_user_id','active'),fields));desired['active']=bool(desired['active'])
            proposal=create_proposal(conn,area,'equipment',ident,dict(current),desired,d['change_reason'],g.user['id'])
        audit(conn,g.user['id'],'equipment_created',ident,area,{'name':fields[0],'inactive_until_approval':critical});conn.commit()
    except Exception:conn.rollback();raise
    return jsonify({'id':ident,'proposal_id':proposal,'status':'draft' if proposal else 'active'}),201

@operations.post('/areas/<area>/equipment/<ident>/edit')
@auth
def edit_equipment(area,ident):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    conn=db();d=body();conn.execute('BEGIN IMMEDIATE')
    try:
        current=conn.execute('SELECT * FROM equipment WHERE id=? AND area_id=?',(ident,area)).fetchone()
        if not current:conn.rollback();return fail('Not found',404)
        fields=equipment_fields(d,current)
        if fields is None or not equipment_assignee_ok(conn,fields[6],area):conn.rollback();return fail('Invalid equipment')
        if (fields[1],fields[2])!=(current['min_c'],current['max_c']) or ((current['min_c'] is not None or current['max_c'] is not None) and (fields[7]!=current['active'] or fields[5]!=current['monitoring_frequency'])):
            if not string(d.get('change_reason'),2000):conn.rollback();return fail('Reason for safety limit required')
            desired=dict(zip(('name','min_c','max_c','category','details','monitoring_frequency','assigned_user_id','active'),fields));desired['active']=bool(desired['active'])
            proposal=create_proposal(conn,area,'equipment',ident,dict(current),desired,d['change_reason'],g.user['id']);conn.commit()
            return jsonify({'proposal_id':proposal,'status':'draft'}),202
        # A newly created controlled device is only a placeholder until its first
        # critical proposal is approved. It must not be activated as an ordinary edit.
        if fields[7] and not current['active'] and current['config_version_id'] is None and conn.execute("SELECT 1 FROM checklist_proposals WHERE area_id=? AND kind='equipment' AND target_id=?",(area,ident)).fetchone():
            conn.rollback();return fail('Initial safety configuration requires approval',409)
        conn.execute('UPDATE equipment SET name=?,min_c=?,max_c=?,category=?,details=?,monitoring_frequency=?,assigned_user_id=?,active=? WHERE id=? AND area_id=?',(*fields,ident,area))
        audit(conn,g.user['id'],'equipment_edited',ident,area,{'previous':dict(current),'new':{'name':fields[0],'min_c':fields[1],'max_c':fields[2],'active':bool(fields[7])}});conn.commit()
    except Exception:conn.rollback();raise
    return ('',204)

@operations.get('/areas/<area>/checklists/<kind>')
@auth
def get_versions(area,kind):
    if not allowed(area): return fail('Forbidden',403)
    if kind not in ('opening','closing'): return fail('Not found',404)
    return jsonify([serialize_version(r) for r in db().execute('SELECT * FROM checklist_versions WHERE area_id=? AND kind=? ORDER BY version DESC',(area,kind))])

def critical_change(previous, questions):
    """Require approval for changed controls and any change to an existing mandatory question."""
    old={q['id']:q for q in (json.loads(previous['questions']) if previous else [])}
    new={q['id']:q for q in questions}
    def critical(q): return bool(q and (q.get('safety_critical') or q.get('temperature') or q.get('temperature_period') or q.get('min') is not None or q.get('max') is not None))
    return any(
        old.get(k)!=new.get(k) and (
            critical(old.get(k)) or critical(new.get(k))
            or bool(old.get(k) and old[k].get('mandatory'))
            or bool(new.get(k) and new[k].get('mandatory') and not (old.get(k) and old[k].get('mandatory')))
        )
        for k in old.keys() | new.keys()
    )

@operations.post('/areas/<area>/checklists/<kind>')
@auth
def add_version(area,kind):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    d=body(); questions=d.get('questions'); base=d.get('base_version'); change=d.get('change')
    if kind not in ('opening','closing') or not valid_questions(questions) or not isinstance(base,int) or isinstance(base,bool) or not string(change,2000) or (area!='bistro-boh' and any(q.get('temperature_period') for q in questions)): return fail('Invalid checklist version')
    conn=db(); conn.execute('BEGIN IMMEDIATE')
    try:
        last=get_latest(conn,area,kind); previous=last['version'] if last else 0
        if previous!=base: conn.rollback(); return fail('Checklist changed; refresh before saving',409)
        ident=uid()
        if critical_change(last,questions):
            ident=create_proposal(conn,area,kind,None,None,questions,change,g.user['id'],previous);conn.commit()
            return jsonify({'id':ident,'status':'draft'}),202
        conn.execute('INSERT INTO checklist_versions(id,area_id,kind,version,questions,change_note,created_by) VALUES(?,?,?,?,?,?,?)',(ident,area,kind,previous+1,dump(questions),change.strip(),g.user['id']))
        audit(conn,g.user['id'],'checklist_published',ident,area,{'kind':kind,'version':previous+1,'change':change.strip()}); conn.commit()
    except Exception: conn.rollback(); raise
    return jsonify({'id':ident,'version':previous+1}),201

@operations.route('/areas/<area>/approval-grants',methods=['GET','POST'])
@auth
def grants(area):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    conn=db()
    if request.method=='GET':
        return jsonify([dict(r) for r in conn.execute('SELECT a.user_id,u.display_name,a.granted_by,a.granted_at FROM approval_grants a JOIN users u ON u.id=a.user_id WHERE a.area_id=? ORDER BY u.display_name',(area,))])
    if g.user['role']!='admin':return fail('Forbidden',403)
    d=body();ident=d.get('user_id');enabled=d.get('enabled')
    if set(d)!={'user_id','enabled'} or not isinstance(ident,str) or not isinstance(enabled,bool):return fail('Invalid grant')
    user=conn.execute("SELECT * FROM users WHERE id=? AND role='manager' AND active=1",(ident,)).fetchone()
    if not user or not can_area(conn,user,area):return fail('Manager must be active and assigned to this area')
    conn.execute('BEGIN IMMEDIATE')
    try:
        if enabled:conn.execute('INSERT OR IGNORE INTO approval_grants(user_id,area_id,granted_by,granted_at) VALUES(?,?,?,?)',(ident,area,g.user['id'],now()))
        else:conn.execute('DELETE FROM approval_grants WHERE user_id=? AND area_id=?',(ident,area))
        audit(conn,g.user['id'],'approval_grant_changed',ident,area,{'enabled':enabled});conn.commit()
    except Exception:conn.rollback();raise
    return ('',204)

@operations.get('/areas/<area>/checklist-proposals')
@auth
def list_proposals(area):
    if not allowed(area,manage=True):return fail('Forbidden',403)
    conn=db();rows=conn.execute('SELECT p.*,u.display_name AS proposer_name,d.decision,d.note AS decision_note,d.decided_by,d.decided_at,d.version_id,v.display_name AS approver_name,s.submitted_at FROM checklist_proposals p JOIN users u ON u.id=p.proposed_by LEFT JOIN checklist_decisions d ON d.proposal_id=p.id LEFT JOIN users v ON v.id=d.decided_by LEFT JOIN proposal_submissions s ON s.proposal_id=p.id WHERE p.area_id=? ORDER BY p.proposed_at DESC,p.id',(area,)).fetchall()
    out=[]
    for r in rows:
        status=r['decision'] or ('draft' if r['flow_version'] and not r['submitted_at'] else 'pending')
        if status in ('draft','pending') and not proposal_fresh(conn,r):status='superseded'
        data={**dict(r),'questions':json.loads(r['questions']),'baseline':json.loads(r['baseline']) if r['baseline'] else None,'status':status,'can_decide':may_approve(conn,g.user,area) and g.user['id']!=r['proposed_by']}
        out.append(data)
    return jsonify(out)

@operations.post('/areas/<area>/checklist-proposals/<ident>/submit')
@auth
def submit_proposal(area,ident):
    if not allowed(area,manage=True):return fail('Forbidden',403)
    conn=db();conn.execute('BEGIN IMMEDIATE')
    try:
        p=conn.execute('SELECT * FROM checklist_proposals WHERE id=? AND area_id=?',(ident,area)).fetchone()
        if not p:conn.rollback();return fail('Not found',404)
        if p['proposed_by']!=g.user['id']:conn.rollback();return fail('Only the proposer may submit',403)
        if not p['flow_version'] or conn.execute('SELECT 1 FROM proposal_submissions WHERE proposal_id=?',(ident,)).fetchone() or conn.execute('SELECT 1 FROM checklist_decisions WHERE proposal_id=?',(ident,)).fetchone():conn.rollback();return fail('Already submitted or decided',409)
        if not proposal_fresh(conn,p):conn.rollback();return fail('Proposal superseded; create a new draft',409)
        conn.execute('INSERT INTO proposal_submissions(proposal_id,submitted_by,submitted_at) VALUES(?,?,?)',(ident,g.user['id'],now()))
        audit(conn,g.user['id'],'proposal_submitted',ident,area);conn.commit()
    except Exception:conn.rollback();raise
    return jsonify({'status':'pending'}),200

@operations.post('/areas/<area>/checklist-proposals/<ident>/decision')
@auth
def decide_proposal(area,ident):
    if not allowed(area,manage=True):return fail('Forbidden',403)
    d=body();decision=d.get('decision');note=d.get('note')
    if set(d)!={'decision','note'} or decision not in ('approved','rejected') or not string(note,2000):return fail('Decision and reason required')
    conn=db();conn.execute('BEGIN IMMEDIATE')
    try:
        p=conn.execute('SELECT * FROM checklist_proposals WHERE id=? AND area_id=?',(ident,area)).fetchone()
        if not p:conn.rollback();return fail('Not found',404)
        if not may_approve(conn,g.user,area) or p['proposed_by']==g.user['id']:conn.rollback();return fail('Independent authorised approver required',403)
        if conn.execute('SELECT 1 FROM checklist_decisions WHERE proposal_id=?',(ident,)).fetchone():conn.rollback();return fail('Proposal already decided',409)
        if p['flow_version'] and not conn.execute('SELECT 1 FROM proposal_submissions WHERE proposal_id=?',(ident,)).fetchone():conn.rollback();return fail('Proposal has not been submitted',409)
        if not proposal_fresh(conn,p):conn.rollback();return fail('Proposal superseded; create a new draft',409)
        version_id=None;version=None;config_id=None;stamp=now()
        if decision=='approved' and p['kind'] in ('opening','closing'):
            version=p['base_version']+1;version_id=uid()
            conn.execute('INSERT INTO checklist_versions(id,area_id,kind,version,questions,change_note,created_by) VALUES(?,?,?,?,?,?,?)',(version_id,area,p['kind'],version,p['questions'],p['change_note'],p['proposed_by']))
        elif decision=='approved' and p['kind'] in ('equipment','task'):
            previous=json.loads(p['baseline']);desired=json.loads(p['questions']);config_id=uid()
            if p['kind']=='equipment':
                fields=equipment_fields(desired,previous)
                if fields is None or not equipment_assignee_ok(conn,fields[6],area):conn.rollback();return fail('Invalid or outdated equipment proposal',409)
                conn.execute('UPDATE equipment SET name=?,min_c=?,max_c=?,category=?,details=?,monitoring_frequency=?,assigned_user_id=?,active=?,config_version_id=? WHERE id=? AND area_id=?',(*fields,config_id,p['target_id'],area))
                current=dict(conn.execute('SELECT * FROM equipment WHERE id=?',(p['target_id'],)).fetchone())
            else:
                from .schedules import validate_task,assignment_ok,task_values,SQL_FIELDS
                t=validate_task({k:v for k,v in desired.items() if k in SQL_FIELDS.split(',')},previous)
                if t is None or not assignment_ok(conn,t,area):conn.rollback();return fail('Invalid or outdated task proposal',409)
                conn.execute('UPDATE scheduled_tasks SET '+','.join(k+'=?' for k in SQL_FIELDS.split(','))+',config_version_id=? WHERE id=? AND area_id=?',(*task_values(t),config_id,p['target_id'],area))
                current=dict(conn.execute('SELECT * FROM scheduled_tasks WHERE id=?',(p['target_id'],)).fetchone())
            version=1+conn.execute('SELECT COUNT(*) FROM configuration_versions WHERE area_id=? AND entity_type=? AND entity_id=?',(area,p['kind'],p['target_id'])).fetchone()[0]
            conn.execute('INSERT INTO configuration_versions(id,area_id,entity_type,entity_id,version,before_json,after_json,proposal_id,proposer_id,proposed_at,approver_id,approved_at,effective_at,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(config_id,area,p['kind'],p['target_id'],version,p['baseline'],dump(current),p['id'],p['proposed_by'],p['proposed_at'],g.user['id'],stamp,stamp,p['change_note']))
        elif decision=='approved':conn.rollback();return fail('Unsupported proposal type',409)
        conn.execute('INSERT INTO checklist_decisions(id,proposal_id,decided_by,decided_at,decision,note,version_id) VALUES(?,?,?,?,?,?,?)',(uid(),ident,g.user['id'],stamp,decision,note.strip(),version_id))
        audit(conn,g.user['id'],'proposal_'+decision,ident,area,{'version_id':version_id,'config_version_id':config_id,'note':note.strip()});conn.commit()
    except Exception:conn.rollback();raise
    return jsonify({'decision':decision,'version':version,'id':version_id or config_id}),201

def checklist_result(version,answers):
    if not isinstance(answers,dict): return None
    questions=[q for q in json.loads(version['questions']) if due(q,datetime.now(UK).date())]
    if not questions: return None
    if set(answers)-{q['id'] for q in questions}: return None
    passed=True
    for q in questions:
        a=answers.get(q['id'],{})
        if not isinstance(a,dict) or set(a)-{'answer','temperature_c','note','photo','exception','corrective_action'}: return None
        answer=a.get('answer')
        if q['mandatory'] and answer not in ('Yes','No'): return None
        if answer not in ('Yes','No',None,''): return None
        if answer=='No': passed=False
        if q['note'] and not string(a.get('note'),2000): return None
        if q['photo'] and not valid_photo(a.get('photo')): return None
        if q['temperature']:
            v=a.get('temperature_c')
            if not number(v): return None
            if (q.get('min') is not None and v<q['min']) or (q.get('max') is not None and v>q['max']): passed=False
    return passed

@operations.post('/areas/<area>/records')
@auth
def add_record(area):
    if not allowed(area,write=True): return fail('Forbidden',403)
    d=body(); activity=d.get('activity'); payload=d.get('data'); action=d.get('corrective_action','')
    if not isinstance(payload,dict) or not isinstance(action,str) or len(action)>2000: return fail('Invalid record')
    submission_id=d.get('submission_id')
    if submission_id is not None and (not isinstance(submission_id,str) or not string(submission_id,100)):
        return fail('Invalid submission identifier')
    conn=db(); version=None; equipment=None
    temperature_slot_id=None; reading_day=None; reading_period=None
    if activity in ('opening','closing'):
        version=get_latest(conn,area,activity)
        if version is None or d.get('checklist_version_id')!=version['id']: return fail('Checklist missing or changed; refresh',409)
        expected={'answers','exception','temperatures','submission_id'}
        if set(payload)-expected or 'answers' not in payload: return fail('Invalid checklist answers')
        result=checklist_result(version,payload['answers'])
        if result is None: return fail('Missing or invalid checklist answers')
        if 'exception' in payload and not valid_diary_exception(payload['exception']):
            return fail('Invalid problem details')
        failed_items=[]
        for question in json.loads(version['questions']):
            if not due(question,datetime.now(UK).date()):
                continue
            answer=payload['answers'].get(question['id'],{})
            answer_failed=answer.get('answer')=='No'
            if question['temperature']:
                measured=answer.get('temperature_c')
                answer_failed=answer_failed or (
                    number(measured) and (
                        question.get('min') is not None and measured<question['min']
                        or question.get('max') is not None and measured>question['max']
                    )
                )
            item_exception=answer.get('exception')
            item_action=answer.get('corrective_action')
            if item_exception is not None or item_action is not None:
                if not valid_diary_exception(item_exception) or not string(item_action,2000):
                    return fail('Every reported checklist problem needs its own corrective action and follow-up')
            elif answer.get('answer')=='No' and not valid_diary_exception(payload.get('exception')):
                return fail('Every reported checklist problem needs problem details')
            elif answer_failed and not string(action,2000):
                return fail('Corrective action is required for every failed checklist item')
            if answer_failed:
                failed_items.append(answer)
        inline_temperatures=[]
        if area=='bistro-boh':
            temperatures=payload.get('temperatures')
            if not isinstance(temperatures,list): return fail('Temperature readings are required',409)
            seen_slots=set()
            slots=conn.execute(
                'SELECT s.slot_id,s.equipment_id,e.id,e.name,e.min_c,e.max_c,e.category,e.active,e.config_version_id '
                'FROM bistro_boh_temperature_slots s JOIN equipment e ON e.id=s.equipment_id '
                'WHERE s.confirmed=1',
            ).fetchall()
            if len(slots)!=5:
                return fail('Confirm all five named BOH units before completing this checklist',409)
            allowed_slots={slot['equipment_id']:slot for slot in slots}
            if len(temperatures)!=5:
                return fail('One fresh reading is required for each of the five BOH units')
            for item in temperatures:
                if not isinstance(item,dict) or set(item)-{'equipment_id','temperature_c','reading_confirmed','exception','corrective_action'}:
                    return fail('Invalid BOH temperature reading')
                slot_id=item.get('equipment_id')
                if slot_id not in allowed_slots or slot_id in seen_slots:
                    return fail('Each BOH unit requires exactly one reading')
                seen_slots.add(slot_id)
                unit=allowed_slots[slot_id]
                if not isinstance(item.get('temperature_c'),(int,float)) or isinstance(item['temperature_c'],bool) or not math.isfinite(item['temperature_c']):
                    return fail(f'Missing actual reading for {unit["name"]}')
                temperature=item['temperature_c']
                if abs(temperature*10-round(temperature*10))>1e-8:
                    return fail('Temperature readings must use 0.1 °C increments')
                if item.get('reading_confirmed') is not True:
                    return fail(f'Confirm the fresh reading for {unit["name"]}')
                if unit['active']!=1 or unit['config_version_id'] is None or (unit['min_c'] is None and unit['max_c'] is None):
                    return fail(f'Approved temperature limits are missing for {unit["name"]}',409)
                passed=(unit['min_c'] is None or temperature>=unit['min_c']) and (unit['max_c'] is None or temperature<=unit['max_c'])
                exception=item.get('exception')
                corrective=item.get('corrective_action','')
                if not passed:
                    if not valid_diary_exception(exception) or not string(corrective,2000):
                        return fail(f'Problem details and corrective action are required for {unit["name"]}')
                    result=False
                elif exception is not None:
                    return fail(f'Satisfactory reading cannot include a problem for {unit["name"]}')
                inline_temperatures.append({
                    'equipment':unit,
                    'temperature':temperature,
                    'passed':passed,
                    'exception':exception,
                    'corrective_action':corrective,
                })
        if area=='deli' and not result and (not valid_diary_exception(payload.get('exception')) or not string(action,2000)):
            return fail('Problem details and corrective action are required')
        if result and 'exception' in payload:
            return fail('Satisfactory checks cannot include problem details')
    elif activity=='temperature':
        allowed_fields={'equipment_id','temperature_c'}|({'exception'} if area in ('deli','bistro-boh') else set())
        if area=='bistro-boh':
            allowed_fields|={'reading_period','reading_confirmed','temperature_slot_id'}
        if set(payload)-allowed_fields or not isinstance(payload.get('equipment_id'),str) or not number(payload.get('temperature_c')): return fail('Invalid temperature')
        equipment=conn.execute('SELECT * FROM equipment WHERE id=? AND area_id=? AND active=1',(payload['equipment_id'],area)).fetchone()
        if equipment is None: return fail('Equipment not found',404)
        if equipment['min_c'] is None and equipment['max_c'] is None: return fail('Equipment has no active temperature limits',409)
        if area=='bistro-boh':
            reading_period=payload.get('reading_period')
            temperature_slot_id=payload.get('temperature_slot_id')
            if reading_period not in ('opening','closing') or payload.get('reading_confirmed') is not True or not isinstance(temperature_slot_id,str):
                return fail('Choose an opening or closing row and confirm a fresh measurement')
            if abs(payload['temperature_c']*10-round(payload['temperature_c']*10))>1e-8:
                return fail('Temperature readings must use 0.1 °C increments')
            slot=conn.execute(
                'SELECT 1 FROM bistro_boh_temperature_slots WHERE slot_id=? AND equipment_id=? AND confirmed=1',
                (temperature_slot_id,equipment['id']),
            ).fetchone()
            if not slot:
                return fail('This paper row is not confirmed against the selected equipment',409)
            reading_day=datetime.now(UK).date().isoformat()
        temp=payload['temperature_c']; result=(equipment['min_c'] is None or temp>=equipment['min_c']) and (equipment['max_c'] is None or temp<=equipment['max_c'])
        if area in ('deli','bistro-boh'):
            if not result and (not valid_diary_exception(payload.get('exception')) or not string(action,2000)): return fail('Problem details and corrective action are required')
            if result and 'exception' in payload: return fail('Satisfactory readings cannot include problem details')
        payload={**payload,'equipment_name_at_reading':equipment['name'],'limits_at_reading':{'min_c':equipment['min_c'],'max_c':equipment['max_c']},'equipment_config_version_id':equipment['config_version_id']}
    elif activity=='diary_problem' and area=='deli':
        if set(payload)!={'problem','affected','follow_up','follow_up_status'} or not valid_diary_exception(payload) or not string(action,2000):
            return fail('Problem, affected food or equipment, follow-up, and corrective action are required')
        result=False
    elif activity=='diary_signoff':
        return fail('Use the manager diary sign-off operation')
    elif activity in ('cleaning','delivery','cook','cool','reheat','hothold','probe','pest','training'):
        # Generic development adapter: no automatic food-specific rule calculation yet.
        if set(payload)!={'description','passed'} or not string(payload.get('description'),2000) or not isinstance(payload.get('passed'),bool): return fail('Invalid record')
        result=payload['passed']
    else: return fail('Unsupported activity')
    if not result and not string(action,2000): return fail('Corrective action is required')
    ident=uid(); conn.execute('BEGIN IMMEDIATE')
    try:
        if submission_id and conn.execute('SELECT 1 FROM records WHERE submission_id=?',(submission_id,)).fetchone():
            conn.rollback(); return fail('This completion has already been submitted',409)
        # Recheck the version after acquiring the write lock to avoid accepting a stale definition.
        if version and get_latest(conn,area,activity)['id']!=version['id']:
            conn.rollback(); return fail('Checklist changed; refresh',409)
        if equipment:
            latest=conn.execute('SELECT * FROM equipment WHERE id=? AND area_id=?',(equipment['id'],area)).fetchone()
            if not latest or dict(latest)!=dict(equipment):
                conn.rollback(); return fail('Equipment changed; refresh',409)
        if activity in ('opening','closing'):
            if area=='bistro-boh':
                if inline_temperatures:
                    period=activity
                    reading_day=datetime.now(UK).date().isoformat()
                    for inline in inline_temperatures:
                        equipment=inline['equipment']
                        slot=conn.execute(
                            'SELECT s.slot_id,s.equipment_id,e.id,e.name,e.min_c,e.max_c,e.category,e.active,e.config_version_id '
                            'FROM bistro_boh_temperature_slots s JOIN equipment e ON e.id=s.equipment_id '
                            'WHERE s.equipment_id=? AND s.confirmed=1',
                            (equipment['id'],),
                        ).fetchone()
                        if not slot or dict(slot)!=dict(equipment):
                            conn.rollback();return fail(f'Equipment configuration changed for {equipment["name"]}; refresh',409)
                        if conn.execute(
                            'SELECT 1 FROM records WHERE area_id=? AND activity=\'temperature\' AND equipment_id=? AND temperature_slot_id=? AND reading_day=? AND reading_period=?',
                            (area,equipment['id'],slot['slot_id'],reading_day,period),
                        ).fetchone():
                            conn.rollback();return fail(f'{equipment["name"]} already has a saved {period} temperature for today',409)
                        temperature_id=uid()
                        temperature_payload={
                            'equipment_id':equipment['id'],
                            'temperature_c':inline['temperature'],
                            'reading_period':period,
                            'reading_confirmed':True,
                            'temperature_slot_id':slot['slot_id'],
                            'equipment_name_at_reading':equipment['name'],
                            'limits_at_reading':{'min_c':equipment['min_c'],'max_c':equipment['max_c']},
                            'equipment_config_version_id':equipment['config_version_id'],
                        }
                        if inline['exception'] is not None:
                            temperature_payload['exception']=inline['exception']
                        conn.execute(
                            'INSERT INTO records(id,area_id,activity,user_id,display_name,passed,corrective_action,equipment_id,checklist_version_id,data,reading_day,reading_period,temperature_slot_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                            (temperature_id,area,'temperature',g.user['id'],g.user['display_name'],int(inline['passed']),
                             inline['corrective_action'].strip(),equipment['id'],version['id'],
                             dump(temperature_payload),reading_day,period,slot['slot_id']),
                        )
                        if not inline['passed']:
                            submitted_at=conn.execute('SELECT submitted_at FROM records WHERE id=?',(temperature_id,)).fetchone()['submitted_at']
                            capture_exception_alert(conn,area,temperature_id,'temperature',g.user['display_name'],submitted_at,temperature_payload,inline['corrective_action'].strip())
                        audit(conn,g.user['id'],'record_created',temperature_id,area,{'activity':'temperature','linked_checklist':ident,'passed':inline['passed']})
                    equipment=None
                    reading_day=None
        conn.execute(
            'INSERT INTO records(id,area_id,activity,user_id,display_name,passed,corrective_action,equipment_id,checklist_version_id,data,reading_day,reading_period,temperature_slot_id,submission_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (ident,area,activity,g.user['id'],g.user['display_name'],int(result),action.strip(),equipment['id'] if equipment else None,version['id'] if version else None,dump(payload),reading_day,reading_period,temperature_slot_id,submission_id),
        )
        if not result:
            submitted_at=conn.execute('SELECT submitted_at FROM records WHERE id=?',(ident,)).fetchone()['submitted_at']
            capture_exception_alert(conn,area,ident,activity,g.user['display_name'],submitted_at,payload,action.strip())
        audit(conn,g.user['id'],'record_created',ident,area,{'activity':activity,'passed':result}); conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        if submission_id:
            return fail('This completion or temperature reading has already been submitted',409)
        if activity=='temperature' and temperature_slot_id:
            return fail('This opening or closing temperature has already been saved today',409)
        raise
    except Exception: conn.rollback(); raise
    r=conn.execute('SELECT submitted_at FROM records WHERE id=?',(ident,)).fetchone()
    return jsonify({'id':ident,'submitted_at':r['submitted_at'],'passed':result}),201

@operations.post('/areas/<area>/diary-signoffs')
@auth
def diary_signoff(area):
    if area!='deli': return fail('Not found',404)
    if not allowed(area,manage=True): return fail('Authorised manager or owner required',403)
    d=body()
    if set(d)!={'outcome','outstanding_issues'} or d.get('outcome') not in ('satisfactory','outstanding') or not isinstance(d.get('outstanding_issues'),str) or len(d['outstanding_issues'])>2000:
        return fail('A review outcome and valid outstanding-issues field are required')
    if d['outcome']=='outstanding' and not string(d['outstanding_issues'],2000):
        return fail('Describe the outstanding matter')
    if d['outcome']=='satisfactory' and d['outstanding_issues'].strip():
        return fail('A satisfactory review cannot include outstanding matters')
    day=datetime.now(UK).date()
    conn=db(); start,end=bounds(day.isoformat(),day.isoformat()); conn.execute('BEGIN IMMEDIATE')
    try:
        if conn.execute("SELECT 1 FROM records WHERE area_id=? AND activity='diary_signoff' AND submitted_at>=? AND submitted_at<? LIMIT 1",(area,start,end)).fetchone():
            conn.rollback();return fail('A sign-off already exists for today; add an append-only correction if needed',409)
        blockers=diary_signoff_blockers(conn,day)
        if d['outcome']=='satisfactory' and blockers:
            conn.rollback();return jsonify({'error':'Diary cannot be signed off as satisfactory','blockers':blockers}),409
        payload={'review_outcome':d['outcome'],'outstanding_issues':d['outstanding_issues'].strip(),'system_blockers':blockers}
        ident=uid()
        conn.execute('INSERT INTO records(id,area_id,activity,user_id,display_name,passed,corrective_action,data) VALUES(?,?,?,?,?,?,?,?)',(ident,area,'diary_signoff',g.user['id'],g.user['display_name'],int(d['outcome']=='satisfactory'),'',dump(payload)))
        audit(conn,g.user['id'],'diary_signed_off',ident,area,payload)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback();return fail('A sign-off already exists for today',409)
    except Exception:
        conn.rollback();raise
    row=conn.execute('SELECT submitted_at FROM records WHERE id=?',(ident,)).fetchone()
    return jsonify({'id':ident,'submitted_at':row['submitted_at'],'passed':d['outcome']=='satisfactory','system_blockers':blockers}),201

def bounds(start,end):
    try:
        a=date.fromisoformat(start); b=date.fromisoformat(end)
        if a>b or (b-a).days>3660: return None
        lo=datetime.combine(a,time.min,UK).astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
        hi=datetime.combine(b+timedelta(days=1),time.min,UK).astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
        return lo,hi
    except (TypeError,ValueError,OverflowError): return None

def create_operational_record(area, record_type, payload, action, passed):
    conn=db()
    ident=uid()
    stamp=now()
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute(
            'INSERT INTO records(id,area_id,activity,user_id,display_name,passed,corrective_action,data) VALUES(?,?,?,?,?,?,?,?)',
            (ident,area,record_type,g.user['id'],g.user['display_name'],int(passed),action.strip(),dump(payload)),
        )
        conn.execute(
            'INSERT INTO operational_records(id,area_id,record_type,recorded_at,user_id,display_name,passed,corrective_action,data) VALUES(?,?,?,?,?,?,?,?,?)',
            (ident,area,record_type,stamp,g.user['id'],g.user['display_name'],int(passed),action.strip(),dump(payload)),
        )
        audit(conn,g.user['id'],'operational_record_created',ident,area,{'record_type':record_type,'passed':passed})
        if not passed:
            capture_exception_alert(conn,area,ident,record_type,g.user['display_name'],stamp,payload,action.strip())
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return ident,stamp

@operations.post('/areas/<area>/deliveries')
@operations.post('/areas/<area>/delivery')
@auth
def delivery_record(area):
    if not allowed(area,write=True): return fail('Forbidden',403)
    d=body()
    fields={'supplier','description','batch','delivery_condition','outcome','temperature_required','temperature_c','stock_disposition','corrective_action'}
    if set(d)-fields or not string(d.get('supplier'),200) or not string(d.get('description'),2000):
        return fail('Supplier and delivery description are required')
    if d.get('outcome') not in ('accepted','rejected','quarantined'):
        return fail('Outcome must be accepted, rejected or quarantined')
    temperature_required=d.get('temperature_required') is True
    if temperature_required and not number(d.get('temperature_c')):
        return fail('A measured temperature is required')
    if d.get('temperature_c') is not None and not number(d['temperature_c']):
        return fail('Invalid temperature')
    if not isinstance(d.get('temperature_required'),bool) or d.get('delivery_condition') not in ('satisfactory','damaged','unacceptable','quarantined'):
        return fail('Invalid delivery condition')
    if d.get('batch') is not None and not isinstance(d.get('batch'),str):
        return fail('Invalid batch or reference')
    if d.get('stock_disposition') is not None and (not isinstance(d['stock_disposition'],str) or len(d['stock_disposition'])>500):
        return fail('Invalid stock disposition')
    if not isinstance(d.get('corrective_action',''),str) or len(d.get('corrective_action',''))>2000:
        return fail('Invalid corrective action')
    action=d.get('corrective_action','')
    if d['outcome']=='accepted':
        passed=True
        if not isinstance(action,str): return fail('Invalid corrective action')
    else:
        if not string(action,2000): return fail('Corrective action is required')
        passed=d['outcome']=='accepted'
    payload={
        'supplier':d['supplier'].strip(),'description':d['description'].strip(),
        'batch':d.get('batch','').strip(),'delivery_condition':d['delivery_condition'],
        'temperature_required':temperature_required,'temperature_c':d.get('temperature_c'),
        'outcome':d['outcome'],'stock_disposition':d.get('stock_disposition',''),
    }
    ident,stamp=create_operational_record(area,'delivery',payload,action,passed)
    return jsonify({'id':ident,'submitted_at':stamp,'passed':passed}),201

@operations.post('/areas/<area>/service-temperatures')
@operations.post('/areas/<area>/service-temperature')
@auth
def service_temperature_record(area):
    if area!='bistro-boh': return fail('Service temperatures are available only in Bistro Back of House',403)
    if not allowed(area,write=True): return fail('Forbidden',403)
    d=body(); fields={'process','product','batch','temperature_c','approved_limit','approved_min_c','approved_max_c','corrective_action','exception'}
    if set(d)-fields or d.get('process') not in ('Cooking','Reheating','Cooling','Hot holding','Other approved process'):
        return fail('Invalid temperature process')
    if not string(d.get('product'),500) or not number(d.get('temperature_c')):
        return fail('Product and measured temperature are required')
    low=d.get('approved_min_c'); high=d.get('approved_max_c')
    if (low is not None and not number(low)) or (high is not None and not number(high)) or (low is not None and high is not None and low>high):
        return fail('Invalid approved limits')
    temp=d['temperature_c']
    passed=(low is None or temp>=low) and (high is None or temp<=high)
    action=d.get('corrective_action','')
    if not passed and not string(action,2000): return fail('Corrective action is required')
    payload={'process':d['process'],'product':d['product'].strip(),'batch':d.get('batch','').strip(),'temperature_c':temp,
             'approved_min_c':low,'approved_max_c':high,'approved_limit':d.get('approved_limit',''),'exception':d.get('exception')}
    ident,stamp=create_operational_record(area,'service_temperature',payload,action,passed)
    return jsonify({'id':ident,'submitted_at':stamp,'passed':passed}),201

@operations.post('/areas/<area>/food-waste')
@operations.post('/areas/<area>/waste')
@auth
def food_waste_record(area):
    if not allowed(area,write=True): return fail('Forbidden',403)
    d=body(); fields={'food','quantity','unit','reason','disposal_method','incident_id','corrective_action'}
    if set(d)-fields or not string(d.get('food'),500) or not number(d.get('quantity')) or d['quantity']<=0:
        return fail('Food and quantity are required')
    if not string(d.get('unit'),50) or not string(d.get('reason'),500):
        return fail('Unit and reason are required')
    if d.get('incident_id') is not None:
        if not isinstance(d['incident_id'],str): return fail('Invalid incident link')
        conn=db()
        if not conn.execute('SELECT 1 FROM incidents WHERE id=? AND area_id=?',(d['incident_id'],area)).fetchone():
            return fail('Linked incident not found',404)
    action=d.get('corrective_action','')
    payload={'food':d['food'].strip(),'quantity':d['quantity'],'unit':d['unit'].strip(),'reason':d['reason'].strip(),
             'disposal_method':d.get('disposal_method',''),'incident_id':d.get('incident_id')}
    ident,stamp=create_operational_record(area,'food_waste',payload,action,True)
    return jsonify({'id':ident,'submitted_at':stamp,'passed':True}),201

@operations.post('/areas/<area>/probe-calibrations')
@operations.post('/areas/<area>/probe-calibration')
@auth
def probe_calibration_record(area):
    if not allowed(area,write=True): return fail('Forbidden',403)
    d=body(); fields={'probe_identity','test_method','readings','approved_tolerance','min_tolerance','max_tolerance','corrective_action','recheck_required','recheck_at'}
    if set(d)-fields or not string(d.get('probe_identity'),200) or not string(d.get('test_method'),500):
        return fail('Probe identity and test method are required')
    readings=d.get('readings')
    if not isinstance(readings,list) or not 1<=len(readings)<=20 or any(not number(x) for x in readings):
        return fail('Actual readings are required')
    tolerance=d.get('approved_tolerance')
    if tolerance is not None and not number(tolerance):
        return fail('Invalid approved tolerance')
    low=d.get('min_tolerance'); high=d.get('max_tolerance')
    if (low is not None and not number(low)) or (high is not None and not number(high)):
        return fail('Invalid tolerance range')
    # A calibration without an explicitly configured tolerance is reported but never assumed.
    if tolerance is None and low is None and high is None:
        return fail('Applicable approved tolerance or tolerance range is required')
    failures=[]
    for reading in readings:
        if tolerance is not None and abs(reading)>tolerance: failures.append(reading)
        if low is not None and reading<low: failures.append(reading)
        if high is not None and reading>high: failures.append(reading)
    passed=not failures
    action=d.get('corrective_action','')
    if not passed and not string(action,2000): return fail('Corrective action is required')
    if not isinstance(d.get('recheck_required'),bool): return fail('Recheck requirement is required')
    recheck_at=d.get('recheck_at')
    if recheck_at is not None:
        if not isinstance(recheck_at,str) or len(recheck_at)>100:
            return fail('Invalid recheck date or time')
        try:
            datetime.fromisoformat(recheck_at.replace('Z','+00:00'))
        except ValueError:
            return fail('Invalid recheck date or time')
    payload={'probe_identity':d['probe_identity'].strip(),'test_method':d['test_method'].strip(),'readings':readings,
             'approved_tolerance':tolerance,'min_tolerance':low,'max_tolerance':high,'failed_readings':failures,
             'recheck_required':d['recheck_required'],'recheck_at':d.get('recheck_at')}
    ident,stamp=create_operational_record(area,'probe_calibration',payload,action,passed)
    return jsonify({'id':ident,'submitted_at':stamp,'passed':passed}),201

@operations.get('/areas/<area>/operational-records')
@auth
def operational_records(area):
    if not allowed(area): return fail('Forbidden',403)
    dates=bounds(request.args.get('from'),request.args.get('to'))
    if dates is None: return fail('Valid from and to dates are required')
    record_type=request.args.get('type')
    params=[area,*dates]
    sql='SELECT * FROM operational_records WHERE area_id=? AND recorded_at>=? AND recorded_at<?'
    if record_type:
        sql+=' AND record_type=?'; params.append(record_type)
    sql+=' ORDER BY recorded_at DESC, id DESC'
    rows=db().execute(sql,params).fetchall()
    out=[]
    for row in rows:
        item=dict(row); item['data']=json.loads(item['data']); item['passed']=bool(item['passed']); out.append(item)
    return jsonify({'records':out,'timezone':'Europe/London','sfbb_aligned':True})

@operations.get('/areas/<area>/records')
@auth
def list_records(area):
    if not allowed(area): return fail('Forbidden',403)
    dates=bounds(request.args.get('from'),request.args.get('to'))
    if dates is None: return fail('Valid from and to dates are required')
    try: offset=int(request.args.get('offset','0'))
    except ValueError: return fail('Invalid offset')
    if offset<0 or offset>100000: return fail('Invalid offset')
    rows=db().execute('SELECT r.*,c.version AS checklist_version FROM records r LEFT JOIN checklist_versions c ON c.id=r.checklist_version_id WHERE r.area_id=? AND COALESCE(r.original_at,r.submitted_at)>=? AND COALESCE(r.original_at,r.submitted_at)<? ORDER BY COALESCE(r.original_at,r.submitted_at),r.id LIMIT 501 OFFSET ?',(area,*dates,offset)).fetchall()
    out=[]
    for row in rows[:500]:
        item=dict(row); item['data']=json.loads(item['data']); item['passed']=bool(item['passed']);
        # Unreviewed legacy blobs can contain unrelated personal data; do not expose them to inspectors.
        if g.user['role']=='eho' and item['author_status']=='unverified_import':
            item['data']={'redacted':True}; item['import_source_id']=None
        item['corrections']=[dict(c) for c in db().execute('SELECT id,user_id,reason,correction,created_at FROM corrections WHERE record_id=? ORDER BY created_at,id',(item['id'],))]
        out.append(item)
    return jsonify({'records':out,'next_offset':offset+500 if len(rows)>500 else None,'timezone':'Europe/London'})

@operations.post('/areas/<area>/records/<record_id>/corrections')
@auth
def correct_record(area,record_id):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    d=body(); reason=d.get('reason'); correction=d.get('correction'); conn=db()
    if not string(reason,1000) or not string(correction,3000): return fail('A reason and correction are required')
    if not conn.execute('SELECT 1 FROM records WHERE id=? AND area_id=?',(record_id,area)).fetchone(): return fail('Not found',404)
    ident=uid(); conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO corrections(id,record_id,area_id,user_id,reason,correction) VALUES(?,?,?,?,?,?)',(ident,record_id,area,g.user['id'],reason.strip(),correction.strip())); audit(conn,g.user['id'],'record_corrected',ident,area,{'record_id':record_id}); conn.commit()
    except Exception: conn.rollback(); raise
    return jsonify({'id':ident}),201

@operations.post('/areas/<area>/imports')
@auth
def import_record(area):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    d=body(); source=d.get('source_id'); original=d.get('original_at'); raw=d.get('record')
    if not string(source,200) or not isinstance(original,str) or not original.endswith('Z') or not isinstance(raw,dict): return fail('Invalid import')
    try:
        when=datetime.fromisoformat(original.replace('Z','+00:00'))
        if when.tzinfo is None or when>datetime.now(timezone.utc)+timedelta(minutes=5): return fail('Invalid original timestamp')
        original=when.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
        raw_json=dump(raw)
        if len(raw_json)>100000: return fail('Import too large')
    except (ValueError,TypeError): return fail('Invalid import')
    ident=uid(); conn=db(); conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO records(id,area_id,activity,user_id,display_name,passed,corrective_action,data,original_at,import_source_id,author_status) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(ident,area,'historical_import',g.user['id'],g.user['display_name'],0,'Unverified historical import',raw_json,original,source.strip(),'unverified_import'))
        audit(conn,g.user['id'],'record_imported',ident,area,{'source_id':source.strip(),'original_at':original}); conn.commit()
    except sqlite3.IntegrityError: conn.rollback(); return fail('This source record was already imported',409)
    except Exception: conn.rollback(); raise
    return jsonify({'id':ident,'author_status':'unverified_import'}),201

@operations.get('/areas/<area>/audit')
@auth
def area_audit(area):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    return jsonify([dict(r) for r in db().execute('SELECT * FROM audit WHERE area_id=? ORDER BY id DESC LIMIT 500',(area,))])

@operations.route('/areas/<area>/suppliers',methods=['GET','POST'])
@auth
def suppliers(area):
    if not allowed(area,manage=request.method=='POST'): return fail('Forbidden',403)
    conn=db()
    if request.method=='GET': return jsonify([dict(r) for r in conn.execute('SELECT id,area_id,name,details FROM suppliers WHERE area_id=? ORDER BY name',(area,))])
    d=body(); name=d.get('name'); details=d.get('details','')
    if not string(name,200) or not isinstance(details,str) or len(details)>2000: return fail('Invalid supplier')
    ident=uid(); conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO suppliers(id,area_id,name,details) VALUES(?,?,?,?)',(ident,area,name.strip(),details)); audit(conn,g.user['id'],'supplier_created',ident,area); conn.commit()
    except Exception: conn.rollback(); raise
    return jsonify({'id':ident}),201
