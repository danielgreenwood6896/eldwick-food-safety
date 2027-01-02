"""Opaque short-lived sessions and constrained account administration."""
import sqlite3
import secrets
import re
from datetime import datetime, timezone
from flask import Blueprint, current_app, g, jsonify, request
from argon2.exceptions import InvalidHashError, VerificationError
from .core import PH, ROLES, areas_for, audit, auth, can_area, db, digest, fail, later, manage_target, now, password_ok, token, uid, valid_email, valid_name
from .accountability import overall_officer

identity=Blueprint('identity',__name__)

def body():
    value=request.get_json(silent=True)
    return value if isinstance(value,dict) else {}

@identity.get('/practice-accounts')
def practice_accounts():
    if not current_app.config.get('PRACTICE_FIXTURE_MODE'):
        return fail('Practice accounts are disabled',404)
    conn=db()
    aliases=current_app.config.get('PRACTICE_LOGIN_ALIASES') or {}
    result=[]
    for name,key,role in (('Daniel','staff','Owner'),('Marlon','manager','Manager')):
        credentials=aliases.get(key)
        if not isinstance(credentials,dict): continue
        user=conn.execute('SELECT * FROM users WHERE email=? COLLATE NOCASE',(credentials.get('email'),)).fetchone()
        if user and user['active'] and user['role'] in ('admin','manager','staff'):
            result.append({'name':name,'role':role,'areas':areas_for(conn,user),'fictional':True})
    return jsonify(result)

def future_utc(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z',value): return False
    try: return datetime.fromisoformat(value.replace('Z','+00:00')) > datetime.now(timezone.utc)
    except ValueError: return False

@identity.post('/login')
def login():
    data=body(); email=data.get('email',''); password=data.get('password','')
    if not isinstance(email,str) or not isinstance(password,str) or len(email)>254 or len(password)>256: return fail('Invalid credentials',401)
    if current_app.config.get('DEMO_READ_ONLY'): password=password.strip()
    conn=db(); key=digest((request.remote_addr or 'unknown')+'|'+email.strip().lower()); attempt=conn.execute('SELECT * FROM login_attempts WHERE key=?',(key,)).fetchone()
    if attempt and attempt['blocked_until'] and attempt['blocked_until']>now(): return fail('Please try again later',429)
    alias=email.strip().lower()
    aliases=current_app.config.get('PRACTICE_LOGIN_ALIASES')
    practice_key = {'daniel':'staff','marlon':'manager','staff':'staff','manager':'manager'}.get(alias)
    if current_app.config.get('PRACTICE_FIXTURE_MODE') is True and isinstance(aliases,dict) and practice_key:
        credentials=aliases.get(practice_key)
        expected_email=credentials.get('email') if isinstance(credentials,dict) else None
        expected_password=credentials.get('password') if isinstance(credentials,dict) else None
        user=conn.execute('SELECT * FROM users WHERE email=? COLLATE NOCASE',(expected_email,)).fetchone() if isinstance(expected_email,str) else None
        if alias=='daniel': expected_role='admin'
        elif alias=='marlon': expected_role='manager'
        else: expected_role=alias
        valid_target=(
            isinstance(expected_email,str)
            and expected_email.lower().endswith('@example.test')
            and isinstance(expected_password,str)
            and 0<len(expected_password)<=256
            and user is not None
            and user['role']==expected_role
            and 'deli' in areas_for(conn,user)
        )
        ok=valid_target and (
            secrets.compare_digest(password,expected_password)
            or (alias in ('daniel','marlon') and secrets.compare_digest(password,'1234'))
        )
    else:
        user=conn.execute('SELECT * FROM users WHERE email=? COLLATE NOCASE',(email.strip(),)).fetchone()
        try: ok=PH.verify(user['password_hash'] if user else current_app.config['DUMMY_HASH'],password)
        except (VerificationError,InvalidHashError): ok=False
    if current_app.config.get('DEMO_READ_ONLY') and user and user['role']!='eho':
        ok=False
    if not ok or not user or not user['active'] or (user['expires_at'] and user['expires_at']<=now()):
        if attempt and attempt['first_at']>later(-15): count=attempt['count']+1; first=attempt['first_at']
        else: count=1; first=now()
        conn.execute('INSERT INTO login_attempts(key,count,first_at,blocked_until) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET count=excluded.count,first_at=excluded.first_at,blocked_until=excluded.blocked_until',(key,count,first,later(15) if count>=5 else None))
        return fail('Invalid credentials',401)
    conn.execute('DELETE FROM login_attempts WHERE key=?',(key,))
    value=token(); expiry=later(8*60)
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)',(digest(value),user['id'],expiry)); audit(conn,user['id'],'login',user['id']); conn.commit()
    except Exception: conn.rollback(); raise
    return jsonify({'token':value,'expires_at':expiry,'user':{'id':user['id'],'display_name':user['display_name'],'role':user['role'],'areas':areas_for(conn,user),'overall_review_officer':overall_officer(conn,user['id']),'demo_read_only':bool(current_app.config.get('DEMO_READ_ONLY'))}})

@identity.post('/logout')
@auth
def logout():
    conn=db(); conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('DELETE FROM sessions WHERE token_hash=?',(digest(request.headers['Authorization'][7:]),)); audit(conn,g.user['id'],'logout',g.user['id']); conn.commit()
    except Exception: conn.rollback(); raise
    return ('',204)

@identity.get('/me')
@auth
def me():
    conn=db()
    return jsonify({'id':g.user['id'],'display_name':g.user['display_name'],'role':g.user['role'],'areas':areas_for(conn,g.user),'overall_review_officer':overall_officer(conn,g.user['id']),'demo_read_only':bool(current_app.config.get('DEMO_READ_ONLY'))})

@identity.get('/users')
@auth
def list_users():
    if g.user['role'] not in ('admin','manager'): return fail('Forbidden',403)
    conn=db(); result=[]
    for user in conn.execute('SELECT id,email,display_name,role,active,expires_at FROM users ORDER BY display_name,id').fetchall():
        if g.user['role']=='manager' and not manage_target(conn,g.user,user): continue
        result.append({'id':user['id'],'email':user['email'],'display_name':user['display_name'],'role':user['role'],'active':bool(user['active']),'expires_at':user['expires_at'],'areas':areas_for(conn,user)})
    return jsonify(result)

@identity.post('/users')
@auth
def create_user():
    data=body(); email=data.get('email'); name=data.get('display_name'); role=data.get('role'); password=data.get('password'); areas=data.get('areas'); expiry=data.get('expires_at')
    if g.user['role'] not in ('admin','manager'): return fail('Forbidden',403)
    if password is None: password=secrets.token_urlsafe(32)  # reset required; never returned or logged
    if not valid_email(email) or not valid_name(name) or not isinstance(role,str) or role not in ROLES or not password_ok(password) or not isinstance(areas,list) or not all(isinstance(a,str) for a in areas): return fail('Invalid user details')
    conn=db(); allowed=set(areas_for(conn,g.user)); chosen=set(areas)
    if len(chosen)!=len(areas) or not chosen.issubset(allowed) or (role!='admin' and not chosen): return fail('Invalid area assignment')
    if g.user['role']=='manager' and role!='staff': return fail('Forbidden',403)
    if role=='eho' and not future_utc(expiry): return fail('Inspector expiry must be a future UTC timestamp')
    if expiry is not None and not future_utc(expiry): return fail('Invalid expiry')
    ident=uid(); conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO users(id,email,display_name,role,password_hash,expires_at) VALUES(?,?,?,?,?,?)',(ident,email.strip().lower(),name.strip(),role,PH.hash(password),expiry))
        conn.executemany('INSERT INTO user_areas(user_id,area_id) VALUES(?,?)',[(ident,a) for a in sorted(chosen)])
        audit(conn,g.user['id'],'user_created',ident,detail={'role':role,'areas':sorted(chosen),'expires_at':expiry}); conn.commit()
    except sqlite3.IntegrityError: conn.rollback(); return fail('Unable to create user',409)
    except Exception: conn.rollback(); raise
    return jsonify({'id':ident}),201

@identity.post('/users/<user_id>/edit')
@auth
def edit_user(user_id):
    conn=db(); target=conn.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
    if not target: return fail('Not found',404)
    if not manage_target(conn,g.user,target): return fail('Forbidden',403)
    d=body(); name=d.get('display_name'); email=d.get('email'); role=d.get('role'); areas=d.get('areas')
    if not valid_name(name) or not valid_email(email) or not isinstance(role,str) or role not in ROLES or not isinstance(areas,list) or not all(isinstance(a,str) for a in areas): return fail('Invalid user details')
    chosen=set(areas); permitted=set(areas_for(conn,g.user))
    if len(chosen)!=len(areas) or not chosen.issubset(permitted) or (role!='admin' and not chosen): return fail('Invalid area assignment')
    if g.user['role']=='manager' and role!='staff': return fail('Forbidden',403)
    if target['id']==g.user['id'] and (role!=target['role'] or role!='admin'): return fail('Cannot change your own role or area')
    if role=='eho' and not future_utc(target['expires_at']): return fail('Inspector requires future expiry')
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('UPDATE users SET email=?,display_name=?,role=? WHERE id=?',(email.strip().lower(),name.strip(),role,user_id))
        conn.execute('DELETE FROM user_areas WHERE user_id=?',(user_id,))
        conn.executemany('INSERT INTO user_areas(user_id,area_id) VALUES(?,?)',[(user_id,a) for a in sorted(chosen)])
        # Revocation applies changes to every device, even if the user already signed in.
        conn.execute('DELETE FROM sessions WHERE user_id=?',(user_id,))
        audit(conn,g.user['id'],'user_edited',user_id,detail={'role':role,'areas':sorted(chosen)})
        conn.commit()
    except sqlite3.IntegrityError: conn.rollback(); return fail('Unable to update user',409)
    except Exception: conn.rollback(); raise
    return ('',204)

@identity.post('/users/<user_id>/deactivate')
@auth
def deactivate(user_id):
    conn=db(); target=conn.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
    if not target: return fail('Not found',404)
    if not manage_target(conn,g.user,target): return fail('Forbidden',403)
    if target['id']==g.user['id']: return fail('Cannot deactivate your own account')
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('UPDATE users SET active=0 WHERE id=?',(user_id,)); conn.execute('DELETE FROM sessions WHERE user_id=?',(user_id,)); conn.execute('DELETE FROM resets WHERE user_id=?',(user_id,)); audit(conn,g.user['id'],'user_deactivated',user_id); conn.commit()
    except Exception: conn.rollback(); raise
    return ('',204)

@identity.post('/users/<user_id>/reactivate')
@auth
def reactivate(user_id):
    conn=db(); target=conn.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
    if not target: return fail('Not found',404)
    if not manage_target(conn,g.user,target): return fail('Forbidden',403)
    if target['active']: return fail('Account already active',409)
    expiry=target['expires_at']
    if target['role']=='eho':
        expiry=body().get('expires_at')
        if not future_utc(expiry): return fail('Inspector reactivation requires a future UTC expiry')
    elif expiry and not future_utc(expiry):
        return fail('Expired account cannot be reactivated without an updated expiry')
    conn.execute('BEGIN IMMEDIATE')
    try:
        # Reactivation must not make an old password valid again: an authorised
        # operator must issue a fresh reset token through a secure channel.
        conn.execute('UPDATE users SET active=1,expires_at=?,password_hash=? WHERE id=?',(expiry,PH.hash(token()),user_id))
        audit(conn,g.user['id'],'user_reactivated',user_id,detail={'expires_at':expiry,'password_reset_required':True}); conn.commit()
    except Exception: conn.rollback(); raise
    return ('',204)

@identity.post('/users/<user_id>/reset-token')
@auth
def create_reset(user_id):
    conn=db(); target=conn.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
    if not target: return fail('Not found',404)
    if not manage_target(conn,g.user,target): return fail('Forbidden',403)
    if not target['active']: return fail('Account inactive')
    value=token(); expiry=later(30); conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('DELETE FROM resets WHERE user_id=?',(user_id,)); conn.execute('INSERT INTO resets(token_hash,user_id,expires_at) VALUES(?,?,?)',(digest(value),user_id,expiry)); audit(conn,g.user['id'],'reset_issued',user_id); conn.commit()
    except Exception: conn.rollback(); raise
    # Development only: the operator must deliver this token through a secure channel.
    return jsonify({'token':value,'expires_at':expiry})

@identity.post('/reset-password')
def reset_password():
    data=body(); value=data.get('token'); password=data.get('password')
    if not isinstance(value,str) or len(value)>256 or not password_ok(password): return fail('Invalid reset request')
    conn=db(); conn.execute('BEGIN IMMEDIATE')
    try:
        row=conn.execute('SELECT r.user_id FROM resets r JOIN users u ON u.id=r.user_id WHERE r.token_hash=? AND r.used_at IS NULL AND r.expires_at>? AND u.active=1 AND (u.expires_at IS NULL OR u.expires_at>?)',(digest(value),now(),now())).fetchone()
        if not row: conn.rollback(); return fail('Reset token invalid or expired',400)
        conn.execute('UPDATE users SET password_hash=? WHERE id=?',(PH.hash(password),row['user_id']))
        conn.execute('UPDATE resets SET used_at=? WHERE token_hash=?',(now(),digest(value))); conn.execute('DELETE FROM sessions WHERE user_id=?',(row['user_id'],)); audit(conn,row['user_id'],'password_reset',row['user_id']); conn.commit()
    except Exception: conn.rollback(); raise
    return ('',204)
