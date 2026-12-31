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
        if not isinstance(q,dict) or not string(q.get('id'),100) or q['id'] in seen or not string(q.get('text'),500): return False
        seen.add(q['id'])
        if q.get('recurrence') not in ('daily','weekly','monthly'): return False
        if not all(isinstance(q.get(k),bool) for k in ('active','mandatory','temperature','note','photo')): return False
        if 'safety_critical' in q and not isinstance(q['safety_critical'],bool): return False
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

@operations.get('/areas/<area>/equipment')
@auth
def get_equipment(area):
    if not allowed(area): return fail('Forbidden',403)
    return jsonify([dict(r) for r in db().execute('SELECT * FROM equipment WHERE area_id=? ORDER BY name',(area,))])

def equipment_fields(d, current=None):
    current=dict(current) if current else {}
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

@operations.post('/areas/<area>/equipment')
@auth
def add_equipment(area):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    fields=equipment_fields(body()); conn=db()
    if fields is None or not equipment_assignee_ok(conn,fields[6],area): return fail('Invalid equipment')
    ident=uid(); conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO equipment(id,area_id,name,min_c,max_c,category,details,monitoring_frequency,assigned_user_id,active) VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,area,*fields))
        audit(conn,g.user['id'],'equipment_created',ident,area,{'name':fields[0]}); conn.commit()
    except Exception: conn.rollback(); raise
    return jsonify({'id':ident}),201

@operations.post('/areas/<area>/equipment/<ident>/edit')
@auth
def edit_equipment(area,ident):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    conn=db(); current=conn.execute('SELECT * FROM equipment WHERE id=? AND area_id=?',(ident,area)).fetchone()
    if not current: return fail('Not found',404)
    fields=equipment_fields(body(),current)
    if fields is None or not equipment_assignee_ok(conn,fields[6],area): return fail('Invalid equipment')
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('UPDATE equipment SET name=?,min_c=?,max_c=?,category=?,details=?,monitoring_frequency=?,assigned_user_id=?,active=? WHERE id=? AND area_id=?',(*fields,ident,area))
        audit(conn,g.user['id'],'equipment_edited',ident,area,{'previous':dict(current),'new':{'name':fields[0],'min_c':fields[1],'max_c':fields[2],'active':bool(fields[7])}}); conn.commit()
    except Exception: conn.rollback(); raise
    return ('',204)

@operations.get('/areas/<area>/checklists/<kind>')
@auth
def get_versions(area,kind):
    if not allowed(area): return fail('Forbidden',403)
    if kind not in ('opening','closing'): return fail('Not found',404)
    return jsonify([serialize_version(r) for r in db().execute('SELECT * FROM checklist_versions WHERE area_id=? AND kind=? ORDER BY version DESC',(area,kind))])

def critical_change(previous, questions):
    """Server-enforced approval for changed temperature/limit or explicitly critical questions."""
    old={q['id']:q for q in (json.loads(previous['questions']) if previous else [])}
    new={q['id']:q for q in questions}
    def critical(q): return bool(q and (q.get('safety_critical') or q.get('temperature') or q.get('min') is not None or q.get('max') is not None))
    return any(old.get(k)!=new.get(k) and (critical(old.get(k)) or critical(new.get(k))) for k in old.keys() | new.keys())

@operations.post('/areas/<area>/checklists/<kind>')
@auth
def add_version(area,kind):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    d=body(); questions=d.get('questions'); base=d.get('base_version'); change=d.get('change')
    if kind not in ('opening','closing') or not valid_questions(questions) or not isinstance(base,int) or isinstance(base,bool) or not string(change,2000): return fail('Invalid checklist version')
    conn=db(); conn.execute('BEGIN IMMEDIATE')
    try:
        last=get_latest(conn,area,kind); previous=last['version'] if last else 0
        if previous!=base: conn.rollback(); return fail('Checklist changed; refresh before saving',409)
        ident=uid()
        if critical_change(last,questions):
            conn.execute('INSERT INTO checklist_proposals(id,area_id,kind,base_version,questions,change_note,proposed_by,proposed_at) VALUES(?,?,?,?,?,?,?,?)',(ident,area,kind,previous,dump(questions),change.strip(),g.user['id'],now()))
            audit(conn,g.user['id'],'checklist_proposed',ident,area,{'kind':kind,'base_version':previous,'change':change.strip()});conn.commit()
            return jsonify({'id':ident,'status':'pending_approval'}),202
        conn.execute('INSERT INTO checklist_versions(id,area_id,kind,version,questions,change_note,created_by) VALUES(?,?,?,?,?,?,?)',(ident,area,kind,previous+1,dump(questions),change.strip(),g.user['id']))
        audit(conn,g.user['id'],'checklist_published',ident,area,{'kind':kind,'version':previous+1,'change':change.strip()}); conn.commit()
    except Exception: conn.rollback(); raise
    return jsonify({'id':ident,'version':previous+1}),201

@operations.get('/areas/<area>/checklist-proposals')
@auth
def list_proposals(area):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    rows=db().execute('SELECT p.*,d.decision,d.note AS decision_note,d.decided_by,d.decided_at,d.version_id FROM checklist_proposals p LEFT JOIN checklist_decisions d ON d.proposal_id=p.id WHERE p.area_id=? ORDER BY p.proposed_at DESC,p.id',(area,)).fetchall()
    return jsonify([{**dict(r),'questions':json.loads(r['questions']),'status':r['decision'] or 'pending'} for r in rows])

@operations.post('/areas/<area>/checklist-proposals/<ident>/decision')
@auth
def decide_proposal(area,ident):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    d=body(); decision=d.get('decision');note=d.get('note')
    if set(d)!={'decision','note'} or decision not in ('approved','rejected') or not string(note,2000): return fail('Decision and reason required')
    conn=db();conn.execute('BEGIN IMMEDIATE')
    try:
        p=conn.execute('SELECT * FROM checklist_proposals WHERE id=? AND area_id=?',(ident,area)).fetchone()
        if not p:conn.rollback();return fail('Not found',404)
        if p['proposed_by']==g.user['id']:conn.rollback();return fail('Independent approval required',403)
        if conn.execute('SELECT 1 FROM checklist_decisions WHERE proposal_id=?',(ident,)).fetchone():conn.rollback();return fail('Proposal already decided',409)
        version_id=None;version=None
        if decision=='approved':
            last=get_latest(conn,area,p['kind']); previous=last['version'] if last else 0
            if previous!=p['base_version']:conn.rollback();return fail('Checklist changed since proposal; create a fresh proposal',409)
            version=previous+1; version_id=uid()
            conn.execute('INSERT INTO checklist_versions(id,area_id,kind,version,questions,change_note,created_by) VALUES(?,?,?,?,?,?,?)',(version_id,area,p['kind'],version,p['questions'],p['change_note'],p['proposed_by']))
        conn.execute('INSERT INTO checklist_decisions(id,proposal_id,decided_by,decided_at,decision,note,version_id) VALUES(?,?,?,?,?,?,?)',(uid(),ident,g.user['id'],now(),decision,note.strip(),version_id))
        audit(conn,g.user['id'],'checklist_'+decision,ident,area,{'version_id':version_id,'note':note.strip()});conn.commit()
    except Exception:conn.rollback();raise
    return jsonify({'decision':decision,'version':version,'id':version_id}),201

def checklist_result(version,answers):
    if not isinstance(answers,dict): return None
    questions=[q for q in json.loads(version['questions']) if due(q,datetime.now(UK).date())]
    if not questions: return None
    if set(answers)-{q['id'] for q in questions}: return None
    passed=True
    for q in questions:
        a=answers.get(q['id'],{})
        if not isinstance(a,dict) or set(a)-{'answer','temperature_c','note','photo'}: return None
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
    conn=db(); version=None; equipment=None
    if activity in ('opening','closing'):
        version=get_latest(conn,area,activity)
        if version is None or d.get('checklist_version_id')!=version['id']: return fail('Checklist missing or changed; refresh',409)
        if set(payload)!={'answers'}: return fail('Invalid checklist answers')
        result=checklist_result(version,payload['answers'])
        if result is None: return fail('Missing or invalid checklist answers')
    elif activity=='temperature':
        if set(payload)!={'equipment_id','temperature_c'} or not isinstance(payload.get('equipment_id'),str) or not number(payload.get('temperature_c')): return fail('Invalid temperature')
        equipment=conn.execute('SELECT * FROM equipment WHERE id=? AND area_id=? AND active=1',(payload['equipment_id'],area)).fetchone()
        if equipment is None: return fail('Equipment not found',404)
        temp=payload['temperature_c']; result=(equipment['min_c'] is None or temp>=equipment['min_c']) and (equipment['max_c'] is None or temp<=equipment['max_c'])
        payload={**payload,'equipment_name_at_reading':equipment['name'],'limits_at_reading':{'min_c':equipment['min_c'],'max_c':equipment['max_c']}}
    elif activity in ('cleaning','delivery','cook','cool','reheat','hothold','probe','pest','training'):
        # Generic development adapter: no automatic food-specific rule calculation yet.
        if set(payload)!={'description','passed'} or not string(payload.get('description'),2000) or not isinstance(payload.get('passed'),bool): return fail('Invalid record')
        result=payload['passed']
    else: return fail('Unsupported activity')
    if not result and not string(action,2000): return fail('Corrective action is required')
    ident=uid(); conn.execute('BEGIN IMMEDIATE')
    try:
        # Recheck the version after acquiring the write lock to avoid accepting a stale definition.
        if version and get_latest(conn,area,activity)['id']!=version['id']:
            conn.rollback(); return fail('Checklist changed; refresh',409)
        if equipment:
            latest=conn.execute('SELECT * FROM equipment WHERE id=? AND area_id=?',(equipment['id'],area)).fetchone()
            if not latest or dict(latest)!=dict(equipment):
                conn.rollback(); return fail('Equipment changed; refresh',409)
        conn.execute('INSERT INTO records(id,area_id,activity,user_id,display_name,passed,corrective_action,equipment_id,checklist_version_id,data) VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,area,activity,g.user['id'],g.user['display_name'],int(result),action.strip(),equipment['id'] if equipment else None,version['id'] if version else None,dump(payload)))
        audit(conn,g.user['id'],'record_created',ident,area,{'activity':activity,'passed':result}); conn.commit()
    except Exception: conn.rollback(); raise
    r=conn.execute('SELECT submitted_at FROM records WHERE id=?',(ident,)).fetchone()
    return jsonify({'id':ident,'submitted_at':r['submitted_at'],'passed':result}),201

def bounds(start,end):
    try:
        a=date.fromisoformat(start); b=date.fromisoformat(end)
        if a>b or (b-a).days>3660: return None
        lo=datetime.combine(a,time.min,UK).astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
        hi=datetime.combine(b+timedelta(days=1),time.min,UK).astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
        return lo,hi
    except (TypeError,ValueError,OverflowError): return None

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
