"""Area-scoped append-only incident register. Development data only."""
from flask import Blueprint, g, jsonify
from .core import audit, auth, can_area, db, fail, now, uid
from .operations import allowed, body, string

incidents = Blueprint('incidents', __name__)
STATES = {'OPEN','UNDER INVESTIGATION','AWAITING ACTION','RESOLVED','CLOSED'}

def incident_view(conn, row, cutoff=None):
    sql = 'SELECT actor_id,actor_name,created_at,status,note FROM incident_events WHERE incident_id=?'
    args = [row['id']]
    if cutoff is not None:
        sql += ' AND created_at<=?'
        args.append(cutoff)
    events = [dict(e) for e in conn.execute(sql+' ORDER BY id',args)]
    if not events: return None
    out = dict(row); out['history'] = events; out['status'] = events[-1]['status']
    resolved = next((e for e in reversed(events) if e['status']=='RESOLVED'),None)
    closed = next((e for e in reversed(events) if e['status']=='CLOSED'),None)
    out['resolved_at'] = resolved['created_at'] if resolved and out['status'] in ('RESOLVED','CLOSED') else None
    out['closed_at'] = closed['created_at'] if closed else None
    out['closed_by'] = closed['actor_name'] if closed else None
    return out

@incidents.route('/areas/<area>/incidents',methods=['GET','POST'])
@auth
def register(area):
    from flask import request
    if not allowed(area,write=request.method=='POST'): return fail('Forbidden',403)
    conn=db()
    if request.method=='GET':
        rows=conn.execute('SELECT * FROM incidents WHERE area_id=? ORDER BY reported_at DESC,id',(area,)).fetchall()
        return jsonify([incident_view(conn,row) for row in rows])
    d=body()
    if set(d)-{'category','description','affected','equipment_id','corrective_action','responsible_id'}: return fail('Invalid incident')
    category=d.get('category'); description=d.get('description'); affected=d.get('affected',''); action=d.get('corrective_action',''); equipment=d.get('equipment_id'); manager=d.get('responsible_id')
    if not string(category,100) or not string(description,3000) or not isinstance(affected,str) or len(affected)>1000 or not isinstance(action,str) or len(action)>2000: return fail('Invalid incident')
    if equipment is not None and (not isinstance(equipment,str) or not conn.execute('SELECT 1 FROM equipment WHERE id=? AND area_id=?',(equipment,area)).fetchone()): return fail('Invalid equipment')
    if manager is not None:
        if not isinstance(manager,str): return fail('Invalid responsible manager')
        user=conn.execute("SELECT * FROM users WHERE id=? AND active=1 AND role IN ('admin','manager')",(manager,)).fetchone()
        if not user or not can_area(conn,user,area): return fail('Invalid responsible manager')
    ident=uid(); stamp=now(); conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO incidents(id,area_id,reported_by,reporter_name,reported_at,category,description,affected,equipment_id,corrective_action,responsible_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(ident,area,g.user['id'],g.user['display_name'],stamp,category.strip(),description.strip(),affected.strip(),equipment,action.strip(),manager))
        conn.execute('INSERT INTO incident_events(incident_id,area_id,actor_id,actor_name,created_at,status,note) VALUES(?,?,?,?,?,?,?)',(ident,area,g.user['id'],g.user['display_name'],stamp,'OPEN','Incident reported'))
        audit(conn,g.user['id'],'incident_created',ident,area);conn.commit()
    except Exception: conn.rollback();raise
    return jsonify({'id':ident,'reported_at':stamp,'status':'OPEN'}),201

@incidents.post('/areas/<area>/incidents/<ident>/events')
@auth
def add_event(area,ident):
    if not allowed(area,manage=True): return fail('Forbidden',403)
    d=body(); status=d.get('status'); note=d.get('note')
    if set(d)!={'status','note'} or status not in STATES or not string(note,2000): return fail('Status and follow-up note are required')
    conn=db();conn.execute('BEGIN IMMEDIATE')
    try:
        row=conn.execute('SELECT * FROM incidents WHERE id=? AND area_id=?',(ident,area)).fetchone()
        if not row:conn.rollback();return fail('Not found',404)
        last=conn.execute('SELECT status FROM incident_events WHERE incident_id=? ORDER BY id DESC LIMIT 1',(ident,)).fetchone()['status']
        if last=='CLOSED':conn.rollback();return fail('Closed incidents cannot be changed',409)
        if status=='CLOSED' and last!='RESOLVED':conn.rollback();return fail('Resolve the incident before closing',409)
        stamp=now()
        conn.execute('INSERT INTO incident_events(incident_id,area_id,actor_id,actor_name,created_at,status,note) VALUES(?,?,?,?,?,?,?)',(ident,area,g.user['id'],g.user['display_name'],stamp,status,note.strip()))
        audit(conn,g.user['id'],'incident_followup',ident,area,{'status':status});conn.commit()
    except Exception:conn.rollback();raise
    return jsonify({'status':status,'created_at':stamp}),201
