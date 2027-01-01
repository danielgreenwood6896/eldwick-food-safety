"""Opt-in SMTP transport; default scheduler only captures messages, never sends.

Use a private supervisor and verified TLS. Credentials must come from private
process environment, never the frontend or repository.
"""
import json
import os
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urljoin, urlsplit
from .core import can_area, uid
from .management_reports import stamp

def settings_from_env():
    if os.environ.get('FOOD_HUB_ALLOW_EMAIL_DELIVERY')!='yes':
        raise RuntimeError('Email delivery requires explicit FOOD_HUB_ALLOW_EMAIL_DELIVERY=yes')
    config={'host':os.environ.get('FOOD_HUB_SMTP_HOST',''),'port':os.environ.get('FOOD_HUB_SMTP_PORT','587'),'username':os.environ.get('FOOD_HUB_SMTP_USERNAME',''),'password':os.environ.get('FOOD_HUB_SMTP_PASSWORD',''),'sender':os.environ.get('FOOD_HUB_SMTP_FROM',''),'base_url':os.environ.get('FOOD_HUB_PUBLIC_BASE_URL','')}
    try:config['port']=int(config['port'])
    except ValueError:raise RuntimeError('Invalid SMTP port') from None
    parsed=urlsplit(config['base_url'])
    if not config['host'] or not config['sender'] or not config['username'] or not config['password'] or not 1<=config['port']<=65535 or parsed.scheme!='https' or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError('Incomplete or insecure SMTP configuration')
    return config

def render_message(conn,row,config):
    p=json.loads(row['payload']);m=EmailMessage();m['From']=config['sender'];m['To']=row['recipient_email']
    if row['kind']=='urgent_exception':
        m['Subject']='URGENT — Eldwick Food Safety Hub — exception in '+str(row['area_id'])
        lines=[
            'Immediate food-safety exception alert',
            'Area: '+str(row['area_id']),
            'Activity: '+str(p['activity']),
            'Recorded by: '+str(p['reported_by']),
            'Recorded at: '+str(p['submitted_at']),
            'Problem: '+str(p['problem']),
        ]
        if p.get('equipment'):lines.append('Equipment: '+str(p['equipment']))
        if p.get('temperature_c') is not None:lines.append('Temperature: '+str(p['temperature_c'])+' °C')
        if p.get('limits'):lines.append('Recorded limits: '+json.dumps(p['limits'],ensure_ascii=False))
        lines.extend([
            'Corrective action: '+str(p.get('corrective_action') or 'None recorded'),
            'Follow-up: '+str(p.get('follow_up') or 'None recorded'),
            'Follow-up status: '+str(p.get('follow_up_status') or 'not recorded'),
        ])
    elif row['kind']=='daily_report':
        m['Subject']='Eldwick Food Safety Hub — daily report '+p['report_day']
        report=conn.execute('SELECT payload FROM daily_report_snapshots WHERE id=?',(p['report_id'],)).fetchone()
        if not report:raise ValueError('Report snapshot missing')
        data=json.loads(report['payload']); lines=['Daily management snapshot','Generated: '+data['generated_at'],'Source: '+data['source_period'],'']
        for area in data['areas']:
            lines.append(area['area']+': '+', '.join(k+' '+v for k,v in area['categories'].items()))
            for task in area['tasks']:lines.append('  '+task['title']+' — '+task['status']+(' — late' if task['late'] else ''))
            for item in area['temperature_exceptions']:lines.append('  Temperature exception: '+json.dumps(item['description'],ensure_ascii=False))
            for item in area['corrective_actions']:lines.append('  Corrective action: '+item['action'])
            for item in area['escalations']:lines.append('  Escalation: '+item['kind']+' / '+item['state'])
            incidents=area.get('unresolved_incidents')
            if incidents is None: lines.append('  Unresolved incidents: not tracked at generation')
            else:
                lines.append('  Incidents not closed: '+str(len(incidents)))
                for incident in incidents: lines.append('    '+incident['category']+' — '+incident['status']+' — '+incident['description'])
    else:
        m['Subject']='Eldwick Food Safety Hub — '+row['kind']+' outstanding checks'
        lines=['Area: '+str(row['area_id']),'Scheduled: '+p['scheduled_for'],'']
        for task in p['tasks']:
            lines.extend([task['title']+' — '+task['status'],'Responsible: '+task['responsible'],'Deadline: '+(task['deadline'] or 'Not configured')+' UK',urljoin(config['base_url'],task['link']),''])
    if p.get('link'):lines.extend(['',urljoin(config['base_url'],p['link'])])
    m.set_content('\n'.join(lines));return m

def dispatch(conn,asof,config,transport=None):
    """Explicitly deliver captured/failed items; tests inject a fake transport.

    Delivery is at-least-once, not exactly-once: a crash after SMTP acceptance
    requires operator reconciliation before retrying an item left as sending.
    """
    if transport is None:
        def transport(message):
            context=ssl.create_default_context()
            if config['port']==465:
                with smtplib.SMTP_SSL(config['host'],config['port'],context=context,timeout=20) as server:
                    server.login(config['username'],config['password']);server.send_message(message)
            else:
                with smtplib.SMTP(config['host'],config['port'],timeout=20) as server:
                    server.starttls(context=context);server.login(config['username'],config['password']);server.send_message(message)
    ids=[r['id'] for r in conn.execute("SELECT id FROM notification_outbox WHERE delivery_state IN ('captured','failed') ORDER BY created_at,id")]
    result={'sent':0,'failed':0,'cancelled':0}
    for ident in ids:
        conn.execute('BEGIN IMMEDIATE')
        try:
            row=conn.execute("SELECT * FROM notification_outbox WHERE id=? AND delivery_state IN ('captured','failed')",(ident,)).fetchone()
            if not row:conn.rollback();continue
            user=conn.execute('SELECT * FROM users WHERE id=?',(row['recipient_id'],)).fetchone()
            valid=user and user['active'] and user['email']==row['recipient_email'] and (not user['expires_at'] or user['expires_at']>stamp(asof)) and ((row['kind']=='daily_report' and user['role']=='admin') or (row['area_id'] and user['role'] in ('admin','manager') and can_area(conn,user,row['area_id'])))
            if not valid:
                conn.execute("UPDATE notification_outbox SET delivery_state='cancelled' WHERE id=?",(ident,))
                conn.execute('INSERT INTO notification_attempts(id,notification_id,attempted_at,result,detail) VALUES(?,?,?,?,?)',(uid(),ident,stamp(asof),'cancelled','Recipient no longer authorised or address changed'));conn.commit();result['cancelled']+=1;continue
            conn.execute("UPDATE notification_outbox SET delivery_state='sending' WHERE id=?",(ident,));conn.commit()
        except Exception:conn.rollback();raise
        try:
            message=render_message(conn,row,config);transport(message);state='sent';detail='SMTP server accepted message'
        except Exception as exc:
            state='failed';detail='Delivery failed: '+type(exc).__name__ # never record credentials or provider response
        conn.execute('BEGIN IMMEDIATE')
        try:
            conn.execute('UPDATE notification_outbox SET delivery_state=? WHERE id=?',(state,ident))
            conn.execute('INSERT INTO notification_attempts(id,notification_id,attempted_at,result,detail) VALUES(?,?,?,?,?)',(uid(),ident,stamp(asof),state,detail));conn.commit();result[state]+=1
        except Exception:conn.rollback();raise
    return result
