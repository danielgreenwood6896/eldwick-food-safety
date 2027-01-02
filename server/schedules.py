"""Area-scoped task definitions, UK schedules and append-only completions."""
import json
import re
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from flask import Blueprint, current_app, g, jsonify, request
from .core import audit, auth, can_area, db, dump, fail, now, uid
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
    planned=(row is not None and day.weekday() in json.loads(row[0])) or conn.execute('SELECT 1 FROM area_holidays WHERE area_id=? AND day=?',(area,day.isoformat())).fetchone() is not None
    if planned: return True
    return conn.execute(
        "SELECT 1 FROM closure_periods WHERE area_id=? AND active=1 AND start_day<=? AND end_day>=? LIMIT 1",
        (area,day.isoformat(),day.isoformat()),
    ).fetchone() is not None

def task_due(t,day):
    if not t['active']: return False
    anchor=parse_day(t['anchor_date']) if t['anchor_date'] else None
    if anchor and day<anchor: return False
    kind=t['recurrence']; wd=json.loads(t['weekdays']) if isinstance(t['weekdays'],str) else t['weekdays']
    if kind=='daily': return True
    if kind=='weekdays': return day.weekday() in wd
    if kind=='weekly': return True
    if kind=='custom': return bool(anchor and t['interval_days'] and (day-anchor).days%t['interval_days']==0)
    if kind=='four_weekly': return bool(anchor and (day-anchor).days>=0 and (day-anchor).days%28==0)
    if kind=='monthly': return True
    if kind=='quarterly': return True
    if kind=='annually': return bool(anchor and (day.month,day.day)==(anchor.month,anchor.day))
    return False

def period_bounds_for(task, day):
    """Return (period_key,start,end) for period-based recurrences."""
    kind=task['recurrence']
    if kind=='weekly':
        start=day-timedelta(days=day.weekday())
        end=start+timedelta(days=6)
        return 'week:'+start.isoformat(),start,end
    if kind=='monthly':
        start=day.replace(day=1)
        end=(start.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1)
        return 'month:'+start.strftime('%Y-%m'),start,end
    if kind=='quarterly':
        month=((day.month-1)//3)*3+1
        start=date(day.year,month,1)
        next_month=date(start.year+1,1,1) if start.month==10 else date(start.year,start.month+3,1)
        end=next_month-timedelta(days=1)
        return 'quarter:'+start.strftime('%Y-%m'),start,end
    if kind=='four_weekly':
        anchor=parse_day(task['anchor_date']) if task['anchor_date'] else None
        if not anchor or day<anchor: return None
        elapsed=(day-anchor).days
        start=anchor+timedelta(days=(elapsed//28)*28)
        end=start+timedelta(days=27)
        return 'four-week:'+start.isoformat(),start,end
    return None

def sync_task_occurrences(conn,area,day):
    """Create each period occurrence once and preserve missed periods as overdue."""
    generated=0
    closed=is_closed(conn,area,day)
    for occurrence in conn.execute(
        "SELECT id,period_end FROM task_occurrences WHERE area_id=? AND status='outstanding' AND period_end<?",
        (area,day.isoformat()),
    ).fetchall():
        if not closed:
            conn.execute(
                "UPDATE task_occurrences SET status='overdue',overdue_at=COALESCE(overdue_at,?) WHERE id=?",
                (now(),occurrence['id']),
            )
    for row in conn.execute('SELECT * FROM scheduled_tasks WHERE area_id=? AND active=1',(area,)):
        bounds=period_bounds_for(row,day)
        if bounds is None: continue
        key,start,end=bounds
        existing=conn.execute('SELECT id,status FROM task_occurrences WHERE task_id=? AND period_key=?',(row['id'],key)).fetchone()
        if existing:
            if existing['status']=='outstanding' and day>end and not is_closed(conn,area,day):
                conn.execute("UPDATE task_occurrences SET status='overdue',overdue_at=? WHERE id=?",(now(),existing['id']))
            continue
        conn.execute(
            'INSERT INTO task_occurrences(id,task_id,area_id,period_key,period_start,period_end,status) VALUES(?,?,?,?,?,?,?)',
            (uid(),row['id'],area,key,start.isoformat(),end.isoformat(),'overdue' if day>end and not closed else 'outstanding'),
        )
        generated+=1
    return generated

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
        periods=[dict(x) for x in conn.execute(
            'SELECT id,start_day,end_day,reason,active,created_at FROM closure_periods WHERE area_id=? ORDER BY start_day,end_day,id',
            (area,),
        ).fetchall()]
        return jsonify({'closed_weekdays':json.loads(r[0]) if r else [],'holidays':[x[0] for x in conn.execute('SELECT day FROM area_holidays WHERE area_id=? ORDER BY day',(area,))],'closure_periods':periods})
    d=body(); weekdays=d.get('closed_weekdays'); holidays=d.get('holidays'); periods=d.get('closure_periods',[])
    allowed_keys={'closed_weekdays','holidays','closure_periods'}
    if set(d)-allowed_keys or not isinstance(weekdays,list) or any(not isinstance(w,int) or isinstance(w,bool) or not 0<=w<=6 for w in weekdays) or len(set(weekdays))!=len(weekdays) or not isinstance(holidays,list) or len(holidays)>1000 or any(not parse_day(day) for day in holidays) or len(set(holidays))!=len(holidays):
        return fail('Invalid schedule')
    if not isinstance(periods,list) or len(periods)>100:
        return fail('Invalid closure periods')
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO area_schedule(area_id,closed_weekdays) VALUES(?,?) ON CONFLICT(area_id) DO UPDATE SET closed_weekdays=excluded.closed_weekdays',(area,dump(sorted(weekdays))))
        conn.execute('DELETE FROM area_holidays WHERE area_id=?',(area,));conn.executemany('INSERT INTO area_holidays(area_id,day) VALUES(?,?)',[(area,x) for x in sorted(holidays)])
        existing={x['id']:dict(x) for x in conn.execute('SELECT * FROM closure_periods WHERE area_id=?',(area,)).fetchall()}
        seen=set()
        for period in periods:
            if not isinstance(period,dict) or set(period)-{'id','start_day','end_day','reason','active'}:
                conn.rollback();return fail('Invalid closure period')
            start=parse_day(period.get('start_day')); end=parse_day(period.get('end_day')); reason=period.get('reason')
            active=period.get('active',True)
            if not start or not end or start>end or not string(reason,2000) or not isinstance(active,bool):
                conn.rollback();return fail('Invalid closure period')
            ident=period.get('id')
            value={'area_id':area,'start_day':start.isoformat(),'end_day':end.isoformat(),'reason':reason.strip(),'active':int(active)}
            if ident:
                if not isinstance(ident,str) or ident not in existing:
                    conn.rollback();return fail('Unknown closure period',404)
                before=dict(existing[ident]); after={**before,**value}
                conn.execute('UPDATE closure_periods SET start_day=?,end_day=?,reason=?,active=? WHERE id=? AND area_id=?',(value['start_day'],value['end_day'],value['reason'],value['active'],ident,area))
                conn.execute(
                    'INSERT INTO closure_history(closure_id,area_id,action,actor_id,actor_name,before_json,after_json,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                    (ident,area,'changed',g.user['id'],g.user['display_name'],dump(before),dump(after),reason.strip(),now()),
                )
                seen.add(ident)
            else:
                ident=uid()
                conn.execute(
                    'INSERT INTO closure_periods(id,area_id,start_day,end_day,reason,created_by,created_at,active) VALUES(?,?,?,?,?,?,?,?)',
                    (ident,area,value['start_day'],value['end_day'],value['reason'],g.user['id'],now(),value['active']),
                )
                conn.execute(
                    'INSERT INTO closure_history(closure_id,area_id,action,actor_id,actor_name,before_json,after_json,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                    (ident,area,'created',g.user['id'],g.user['display_name'],None,dump(value),reason.strip(),now()),
                )
                seen.add(ident)
        for ident,before in existing.items():
            if ident not in seen and before['active']==1:
                conn.execute('UPDATE closure_periods SET active=0 WHERE id=?',(ident,))
                conn.execute(
                    'INSERT INTO closure_history(closure_id,area_id,action,actor_id,actor_name,before_json,after_json,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                    (ident,area,'removed',g.user['id'],g.user['display_name'],dump(before),'{}','Closure period removed',now()),
                )
        audit(conn,g.user['id'],'schedule_edited',area,area,d);conn.commit()
    except Exception: conn.rollback(); raise
    return ('',204)

@schedules.get('/areas/<area>/tasks/today')
@auth
def today_tasks(area):
    if not allowed(area): return fail('Forbidden',403)
    conn=db(); now=datetime.now(timezone.utc); today=now.astimezone(UK).date(); closed=is_closed(conn,area,today); out=[]
    if not current_app.config.get('DEMO_READ_ONLY'):
        sync_task_occurrences(conn,area,today)
        conn.commit()
    for row in conn.execute('SELECT * FROM scheduled_tasks WHERE area_id=? ORDER BY sort_order,title',(area,)):
        period=period_bounds_for(row,today)
        occurrence=None
        if period:
            key=period[0]
            occurrence=conn.execute('SELECT * FROM task_occurrences WHERE task_id=? AND period_key=?',(row['id'],key)).fetchone()
        completion=None
        if occurrence and occurrence['record_id']:
            completion=conn.execute('SELECT r.data FROM records r WHERE r.id=?',(occurrence['record_id'],)).fetchone()
        if not completion:
            completion=conn.execute('SELECT r.data FROM task_completions c JOIN records r ON r.id=c.record_id WHERE c.task_id=? AND c.scheduled_for=?',(row['id'],today.isoformat())).fetchone()
        if not completion and not task_due(row,today) and row['recurrence'] not in ('weekly','monthly','quarterly','four_weekly'): continue
        t=json.loads(completion['data'])['task_snapshot'] if completion else serial_task(row)
        if g.user['role']=='staff' and ((t['assigned_user_id'] and t['assigned_user_id']!=g.user['id']) or (t['assigned_role'] and t['assigned_role']!='staff')): continue
        deadline=deadline_instant(today,t['deadline'])
        status='COMPLETE' if completion else 'OVERDUE' if (occurrence and occurrence['status']=='overdue') else 'TIME_UNAVAILABLE' if t['deadline'] and deadline is None else 'OVERDUE' if deadline and now>=deadline else 'INCOMPLETE'
        t['status']='CLOSED' if closed and not completion else status
        t['scheduled_for']=today.isoformat();t['due_at_utc']=deadline.isoformat().replace('+00:00','Z') if deadline else None
        if occurrence:
            t['period_key']=occurrence['period_key'];t['period_start']=occurrence['period_start'];t['period_end']=occurrence['period_end']
            t['late_completed']=bool(occurrence['late_completed'])
        out.append(t)
    return jsonify(out)

@schedules.get('/areas/<area>/task-occurrences')
@auth
def task_occurrences(area):
    if not allowed(area): return fail('Forbidden',403)
    today=datetime.now(UK).date()
    conn=db(); sync_task_occurrences(conn,area,today); conn.commit()
    rows=conn.execute(
        'SELECT o.*,t.title,t.recurrence FROM task_occurrences o JOIN scheduled_tasks t ON t.id=o.task_id '
        'WHERE o.area_id=? ORDER BY o.period_start DESC,o.period_key,t.title',
        (area,),
    ).fetchall()
    out=[]
    for row in rows:
        item=dict(row)
        item['late_completed']=bool(item['late_completed'])
        out.append(item)
    if g.user['role']=='staff':
        out=[x for x in out if (not x.get('assigned_user_id') or x['assigned_user_id']==g.user['id'])]
    return jsonify(out)

@schedules.post('/areas/<area>/tasks/<ident>/complete')
@auth
def complete_task(area,ident):
    if not allowed(area,write=True): return fail('Forbidden',403)
    conn=db(); row=conn.execute('SELECT * FROM scheduled_tasks WHERE id=? AND area_id=?',(ident,area)).fetchone(); today=datetime.now(UK).date()
    d=body()
    scheduled_value=d.get('scheduled_for')
    scheduled_day=today if scheduled_value is None else parse_day(scheduled_value)
    if scheduled_value is not None and scheduled_day is None: return fail('Invalid scheduled date')
    period_recurrence=row and row['recurrence'] in ('weekly','monthly','quarterly','four_weekly')
    if not row or not row['active'] or (not period_recurrence and not task_due(row,scheduled_day)) or is_closed(conn,area,scheduled_day): return fail('Task not due',404)
    if g.user['role']=='staff' and ((row['assigned_user_id'] and row['assigned_user_id']!=g.user['id']) or (row['assigned_role'] and row['assigned_role']!='staff')): return fail('Forbidden',403)
    action=d.get('corrective_action',''); note=d.get('note',''); temp=d.get('temperature_c'); photo=d.get('photo'); passed=d.get('passed')
    allowed_fields={'passed','scheduled_for','corrective_action','note','temperature_c','photo'}|({'exception'} if area=='deli' else set())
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
    snap=serial_task(row); data={'task_snapshot':snap,'scheduled_for':scheduled_day.isoformat(),'note':note,'temperature_c':temp}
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
        conn.execute('INSERT INTO task_completions(id,task_id,area_id,scheduled_for,record_id) VALUES(?,?,?,?,?)',(uid(),ident,area,scheduled_day.isoformat(),record_id))
        period=period_bounds_for(row,scheduled_day)
        if period:
            key,start,end=period
            occurrence=conn.execute('SELECT id,status FROM task_occurrences WHERE task_id=? AND period_key=?',(ident,key)).fetchone()
            if not occurrence:
                conn.execute(
                    'INSERT INTO task_occurrences(id,task_id,area_id,period_key,period_start,period_end,status,record_id,completed_at,late_completed) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (uid(),ident,area,key,start.isoformat(),end.isoformat(),'completed',record_id,now(),int(today>end)),
                )
            else:
                conn.execute(
                    "UPDATE task_occurrences SET status='completed',record_id=?,completed_at=?,late_completed=? WHERE id=?",
                    (record_id,now(),int(today>period[2]),occurrence['id']),
                )
        audit(conn,g.user['id'],'task_completed',record_id,area,{'task_id':ident,'scheduled_for':scheduled_day.isoformat(),'actual_completion':now()});conn.commit()
    except sqlite3.IntegrityError: conn.rollback();return fail('Task already completed for this date',409)
    except Exception: conn.rollback();raise
    submitted=conn.execute('SELECT submitted_at FROM records WHERE id=?',(record_id,)).fetchone()[0]
    return jsonify({'id':record_id,'submitted_at':submitted,'passed':passed}),201
