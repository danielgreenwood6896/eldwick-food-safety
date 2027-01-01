"""Area-scoped task definitions, UK schedules and append-only completions."""
import json
import re
import sqlite3
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo
from flask import Blueprint, g, jsonify, request
from .core import audit, auth, can_area, db, dump, fail, uid
from .operations import allowed, body, number, string, valid_photo, create_proposal

schedules=Blueprint('schedules',__name__)
UK=ZoneInfo('Europe/London')
RECURRENCES={'daily','weekdays','weekly','monthly','four_weekly','quarterly','annually','custom'}
CATEGORIES={'opening','afternoon','closing','cleaning','temperature','delivery','maintenance','other'}
FIELDS={'title','recurrence','assigned_user_id','deadline','category','instructions','priority','mandatory','sort_order','weekdays','anchor_date','interval_days','assigned_role','requires_temperature','requires_photo','requires_note','min_c','max_c','active','safety_critical'}

def parse_day(value):
    try:
        if not isinstance(value,str): return None
        parsed=date.fromisoformat(value)
        return parsed if parsed.isoformat()==value else None
    except ValueError: return None

def deadline_instant(day,wall):
    """None for missing, nonexistent or ambiguous UK wall times; never guess a DST fold."""
    if wall is None: return None
    hh,mm=map(int,wall.split(':')); naive=datetime.combine(day,time(hh,mm))
    a=naive.replace(tzinfo=UK,fold=0); b=naive.replace(tzinfo=UK,fold=1)
    if a.utcoffset()!=b.utcoffset(): return None
    return a.astimezone(timezone.utc)

def is_closed(conn,area,day):
    row=conn.execute('SELECT closed_weekdays FROM area_schedule WHERE area_id=?',(area,)).fetchone()
    return (row is not None and day.weekday() in json.loads(row[0])) or conn.execute('SELECT 1 FROM area_holidays WHERE area_id=? AND day=?',(area,day.isoformat())).fetchone() is not None

def task_due(t,day):
    if not t['active']: return False
    anchor=parse_day(t['anchor_date']) if t['anchor_date'] else None
    if anchor and day<anchor: return False
    kind=t['recurrence']; wd=json.loads(t['weekdays']) if isinstance(t['weekdays'],str) else t['weekdays']
    if kind=='daily': return True
    if kind=='weekdays': return day.weekday() in wd
    if kind=='weekly': return day.weekday() in (wd or [0])
    if kind=='custom': return bool(anchor and t['interval_days'] and (day-anchor).days%t['interval_days']==0)
    if kind=='four_weekly': return bool(anchor and (day-anchor).days%28==0)
    if kind=='monthly': return day.day==(anchor.day if anchor else 1)
    if kind=='quarterly': return bool(anchor and day.day==anchor.day and ((day.year-anchor.year)*12+day.month-anchor.month)%3==0)
    if kind=='annually': return bool(anchor and (day.month,day.day)==(anchor.month,anchor.day))
    return False

def serial_task(row):
    v=dict(row); v['weekdays']=json.loads(v['weekdays']);
    for k in ('active','mandatory','requires_temperature','requires_photo','requires_note','safety_critical'): v[k]=bool(v[k])
    return v

def validate_task(data,current=None):
    if not isinstance(data,dict) or set(data)-FIELDS: return None
    base=serial_task(current) if current else {'title':'','recurrence':'daily','assigned_user_id':None,'deadline':None,'category':'other','instructions':'','priority':'normal','mandatory':True,'sort_order':0,'weekdays':[],'anchor_date':None,'interval_days':None,'assigned_role':None,'requires_temperature':False,'requires_photo':False,'requires_note':False,'min_c':None,'max_c':None,'active':True,'safety_critical':False}
    base.update(data)
    if not string(base['title'],200) or base['recurrence'] not in RECURRENCES or base['category'] not in CATEGORIES or base['priority'] not in {'low','normal','high'}: return None
    if not isinstance(base['instructions'],str) or len(base['instructions'])>2000: return None
    if any(not isinstance(base[x],bool) for x in ('mandatory','active','requires_temperature','requires_photo','requires_note','safety_critical')): return None
    if not isinstance(base['sort_order'],int) or isinstance(base['sort_order'],bool) or abs(base['sort_order'])>100000: return None
    if base['deadline'] is not None and (not isinstance(base['deadline'],str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',base['deadline'])): return None
    weekdays=base['weekdays']
    if not isinstance(weekdays,list) or any(not isinstance(w,int) or isinstance(w,bool) or w<0 or w>6 for w in weekdays) or len(set(weekdays))!=len(weekdays): return None
    if base['recurrence']=='weekdays' and not weekdays: return None
    if base['recurrence']=='weekly' and len(weekdays)>1: return None
    if base['anchor_date'] is not None and not parse_day(base['anchor_date']): return None
    if base['recurrence'] in ('four_weekly','quarterly','annually','custom') and not base['anchor_date']: return None
    interval=base['interval_days']
    if interval is not None and (not isinstance(interval,int) or isinstance(interval,bool) or not 1<=interval<=3660): return None
    if base['recurrence']=='custom' and interval is None: return None
    if base['assigned_role'] not in (None,'staff','manager','admin') or (base['assigned_user_id'] is not None and not isinstance(base['assigned_user_id'],str)): return None
    if base['assigned_user_id'] and base['assigned_role']: return None
    if any(base[k] is not None and not number(base[k]) for k in ('min_c','max_c')): return None
    if base['min_c'] is not None and base['max_c'] is not None and base['min_c']>base['max_c']: return None
    return base

def assignment_ok(conn,t,area):
    if not t['assigned_user_id']: return True
    user=conn.execute('SELECT * FROM users WHERE id=? AND active=1',(t['assigned_user_id'],)).fetchone()
    return user is not None and user['role']!='eho' and can_area(conn,user,area)

def task_values(t):
    return (t['title'].strip(),t['recurrence'],t['assigned_user_id'],t['deadline'],t['category'],t['instructions'].strip(),t['priority'],int(t['mandatory']),t['sort_order'],dump(sorted(t['weekdays'])),t['anchor_date'],t['interval_days'],t['assigned_role'],int(t['requires_temperature']),int(t['requires_photo']),int(t['requires_note']),t['min_c'],t['max_c'],int(t['active']),int(t['safety_critical']))

SQL_FIELDS='title,recurrence,assigned_user_id,deadline,category,instructions,priority,mandatory,sort_order,weekdays,anchor_date,interval_days,assigned_role,requires_temperature,requires_photo,requires_note,min_c,max_c,active,safety_critical'

def critical_task(t):
    return bool(t['safety_critical'] or t['requires_temperature'] or t['min_c'] is not None or t['max_c'] is not None)

@schedules.route('/areas/<area>/tasks',methods=['GET','POST'])
@auth
def tasks(area):
    if not allowed(area,manage=request.method=='POST'):return fail('Forbidden',403)
    conn=db()
    if request.method=='GET':
        if g.user['role']=='staff': rows=conn.execute("SELECT * FROM scheduled_tasks WHERE area_id=? AND active=1 AND (assigned_user_id IS NULL OR assigned_user_id=?) AND (assigned_role IS NULL OR assigned_role='staff') ORDER BY sort_order,title",(area,g.user['id']))
        else: rows=conn.execute('SELECT * FROM scheduled_tasks WHERE area_id=? ORDER BY sort_order,title',(area,))
        return jsonify([serial_task(r) for r in rows])
    d=body();reason=d.pop('change_reason',None);t=validate_task(d)
    if not t or not assignment_ok(conn,t,area):return fail('Invalid task or assignee')
    critical=critical_task(t)
    if critical and not string(reason,2000):return fail('Reason for critical task required')
    ident=uid();conn.execute('BEGIN IMMEDIATE')
    try:
        initial={**t,'min_c':None,'max_c':None,'requires_temperature':False,'safety_critical':False,'active':False} if critical else t
        conn.execute(f'INSERT INTO scheduled_tasks(id,area_id,{SQL_FIELDS}) VALUES({",".join("?" for _ in range(2+len(SQL_FIELDS.split(","))))})',(ident,area,*task_values(initial)))
        proposal=None
        if critical:
            current=conn.execute('SELECT * FROM scheduled_tasks WHERE id=?',(ident,)).fetchone()
            proposal=create_proposal(conn,area,'task',ident,dict(current),t,reason,g.user['id'])
        audit(conn,g.user['id'],'task_created',ident,area,{'task':initial,'inactive_until_approval':critical});conn.commit()
    except Exception:conn.rollback();raise
    return jsonify({'id':ident,'proposal_id':proposal,'status':'draft' if proposal else 'active'}),201

@schedules.post('/areas/<area>/tasks/<ident>/edit')
@auth
def edit_task(area,ident):
    if not allowed(area,manage=True):return fail('Forbidden',403)
    conn=db();d=body();reason=d.pop('change_reason',None);conn.execute('BEGIN IMMEDIATE')
    try:
        row=conn.execute('SELECT * FROM scheduled_tasks WHERE id=? AND area_id=?',(ident,area)).fetchone()
        if not row:conn.rollback();return fail('Not found',404)
        t=validate_task(d,row)
        if not t or not assignment_ok(conn,t,area):conn.rollback();return fail('Invalid task or assignee')
        old=serial_task(row);keys=('requires_temperature','min_c','max_c','safety_critical','instructions','requires_note','requires_photo','active','mandatory','recurrence','weekdays','anchor_date','interval_days','deadline')
        critical=(critical_task(old) or critical_task(t)) and any(old[k]!=t[k] for k in keys)
        if critical:
            if not string(reason,2000):conn.rollback();return fail('Reason for critical task required')
            proposal=create_proposal(conn,area,'task',ident,dict(row),t,reason,g.user['id']);conn.commit()
            return jsonify({'proposal_id':proposal,'status':'draft'}),202
        # Do not activate the unconfigured placeholder of a new critical task.
        if t['active'] and not row['active'] and row['config_version_id'] is None and conn.execute("SELECT 1 FROM checklist_proposals WHERE area_id=? AND kind='task' AND target_id=?",(area,ident)).fetchone():
            conn.rollback();return fail('Initial safety configuration requires approval',409)
        conn.execute('UPDATE scheduled_tasks SET '+','.join(k+'=?' for k in SQL_FIELDS.split(','))+' WHERE id=? AND area_id=?',(*task_values(t),ident,area))
        audit(conn,g.user['id'],'task_edited',ident,area,{'previous':old,'new':t});conn.commit()
    except Exception:conn.rollback();raise
    return ('',204)

@schedules.route('/areas/<area>/schedule',methods=['GET','POST'])
@auth
def area_schedule(area):
    if not allowed(area,manage=request.method=='POST'): return fail('Forbidden',403)
    conn=db()
    if request.method=='GET':
        r=conn.execute('SELECT closed_weekdays FROM area_schedule WHERE area_id=?',(area,)).fetchone()
        return jsonify({'closed_weekdays':json.loads(r[0]) if r else [],'holidays':[x[0] for x in conn.execute('SELECT day FROM area_holidays WHERE area_id=? ORDER BY day',(area,))]})
    d=body(); weekdays=d.get('closed_weekdays'); holidays=d.get('holidays')
    if set(d)!={'closed_weekdays','holidays'} or not isinstance(weekdays,list) or any(not isinstance(w,int) or isinstance(w,bool) or not 0<=w<=6 for w in weekdays) or len(set(weekdays))!=len(weekdays) or not isinstance(holidays,list) or len(holidays)>1000 or any(not parse_day(day) for day in holidays) or len(set(holidays))!=len(holidays): return fail('Invalid schedule')
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO area_schedule(area_id,closed_weekdays) VALUES(?,?) ON CONFLICT(area_id) DO UPDATE SET closed_weekdays=excluded.closed_weekdays',(area,dump(sorted(weekdays))))
        conn.execute('DELETE FROM area_holidays WHERE area_id=?',(area,));conn.executemany('INSERT INTO area_holidays(area_id,day) VALUES(?,?)',[(area,x) for x in sorted(holidays)])
        audit(conn,g.user['id'],'schedule_edited',area,area,d);conn.commit()
    except Exception: conn.rollback(); raise
    return ('',204)

@schedules.get('/areas/<area>/tasks/today')
@auth
def today_tasks(area):
    if not allowed(area): return fail('Forbidden',403)
    conn=db(); now=datetime.now(timezone.utc); today=now.astimezone(UK).date(); closed=is_closed(conn,area,today); out=[]
    for row in conn.execute('SELECT * FROM scheduled_tasks WHERE area_id=? ORDER BY sort_order,title',(area,)):
        completion=conn.execute('SELECT r.data FROM task_completions c JOIN records r ON r.id=c.record_id WHERE c.task_id=? AND c.scheduled_for=?',(row['id'],today.isoformat())).fetchone()
        if not completion and not task_due(row,today): continue
        # Completed tasks display the immutable definition used at submission, not today's edited configuration.
        t=json.loads(completion['data'])['task_snapshot'] if completion else serial_task(row)
        if g.user['role']=='staff' and ((t['assigned_user_id'] and t['assigned_user_id']!=g.user['id']) or (t['assigned_role'] and t['assigned_role']!='staff')): continue
        deadline=deadline_instant(today,t['deadline'])
        t['status']='CLOSED' if closed else 'COMPLETE' if completion else 'TIME_UNAVAILABLE' if t['deadline'] and deadline is None else 'OVERDUE' if deadline and now>=deadline else 'INCOMPLETE'
        t['scheduled_for']=today.isoformat();t['due_at_utc']=deadline.isoformat().replace('+00:00','Z') if deadline else None
        out.append(t)
    return jsonify(out)

@schedules.post('/areas/<area>/tasks/<ident>/complete')
@auth
def complete_task(area,ident):
    if not allowed(area,write=True): return fail('Forbidden',403)
    conn=db(); row=conn.execute('SELECT * FROM scheduled_tasks WHERE id=? AND area_id=?',(ident,area)).fetchone(); today=datetime.now(UK).date()
    if not row or not row['active'] or not task_due(row,today) or is_closed(conn,area,today): return fail('Task not due',404)
    if g.user['role']=='staff' and ((row['assigned_user_id'] and row['assigned_user_id']!=g.user['id']) or (row['assigned_role'] and row['assigned_role']!='staff')): return fail('Forbidden',403)
    d=body(); action=d.get('corrective_action',''); note=d.get('note',''); temp=d.get('temperature_c'); photo=d.get('photo'); passed=d.get('passed')
    allowed_fields={'passed','corrective_action','note','temperature_c','photo'}|({'exception'} if area=='deli' else set())
    if set(d)-allowed_fields or not isinstance(passed,bool) or not isinstance(action,str) or len(action)>2000 or not isinstance(note,str) or len(note)>2000: return fail('Invalid completion')
    if row['requires_note'] and not string(note,2000): return fail('Explanatory note is required')
    if row['requires_photo'] and not valid_photo(photo): return fail('Valid photo is required')
    if row['requires_temperature'] and not number(temp): return fail('Temperature is required')
    if temp is not None and not number(temp): return fail('Invalid temperature')
    if temp is not None and ((row['min_c'] is not None and temp<row['min_c']) or (row['max_c'] is not None and temp>row['max_c'])): passed=False
    exception=d.get('exception')
    if area=='deli':
        from .operations import valid_diary_exception
        if not passed and (not valid_diary_exception(exception) or not string(action,2000)): return fail('Problem details and corrective action are required')
        if passed and exception is not None: return fail('Satisfactory tasks cannot include problem details')
    if not passed and not string(action,2000): return fail('Corrective action is required')
    snap=serial_task(row); data={'task_snapshot':snap,'scheduled_for':today.isoformat(),'note':note,'temperature_c':temp}
    if exception is not None: data['exception']=exception
    if photo is not None:
        if not valid_photo(photo): return fail('Invalid photo')
        data['photo']=photo
    record_id=uid();conn.execute('BEGIN IMMEDIATE')
    try:
        # Re-read under the write lock; never complete a changed definition accidentally.
        latest=conn.execute('SELECT * FROM scheduled_tasks WHERE id=? AND area_id=?',(ident,area)).fetchone()
        if dict(latest)!=dict(row): conn.rollback(); return fail('Task changed; refresh',409)
        conn.execute('INSERT INTO records(id,area_id,activity,user_id,display_name,passed,corrective_action,data) VALUES(?,?,?,?,?,?,?,?)',(record_id,area,'task',g.user['id'],g.user['display_name'],int(passed),action.strip(),dump(data)))
        conn.execute('INSERT INTO task_completions(id,task_id,area_id,scheduled_for,record_id) VALUES(?,?,?,?,?)',(uid(),ident,area,today.isoformat(),record_id))
        audit(conn,g.user['id'],'task_completed',record_id,area,{'task_id':ident,'scheduled_for':today.isoformat()});conn.commit()
    except sqlite3.IntegrityError: conn.rollback();return fail('Task already completed for this date',409)
    except Exception: conn.rollback();raise
    submitted=conn.execute('SELECT submitted_at FROM records WHERE id=?',(record_id,)).fetchone()[0]
    return jsonify({'id':record_id,'submitted_at':submitted,'passed':passed}),201
