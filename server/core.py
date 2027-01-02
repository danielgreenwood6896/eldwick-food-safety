"""Shared database, authentication and access-control helpers."""
import hashlib
import json
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError, VerificationError
from flask import Flask, current_app, g, jsonify, request

PH = PasswordHasher()
AREAS = [('bistro-foh','Bistro Front of House'),('bistro-boh','Bistro Back of House'),('deli','The Deli'),('creamery','Eldwick Creamery')]
ROLES = {'admin','manager','staff','eho'}
DEMO_GET_ENDPOINTS = {
    'identity.me',
    'operations.get_equipment', 'operations.latest_equipment_temperature',
    'operations.bistro_boh_temperature_slots', 'operations.get_versions',
    'operations.operational_records', 'operations.list_records',
    'schedules.today_tasks', 'schedules.area_schedule',
    'incidents.register', 'archives.list_archives',
    'archives.archive_metadata', 'archives.archive_download',
    'licensing.configuration', 'licensing.register',
    'accountability.weekly_reviews', 'accountability.four_weekly_reviews',
    'creamery_batches.get_batch_configuration', 'creamery_batches.list_batches',
    'creamery_batches.get_batch', 'creamery_batches.list_makesheet_templates',
}

def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')

def later(minutes):
    return (datetime.now(timezone.utc)+timedelta(minutes=minutes)).isoformat(timespec='milliseconds').replace('+00:00','Z')

def uid(): return str(uuid.uuid4())
def token(): return secrets.token_urlsafe(32)
def digest(value): return hashlib.sha256(value.encode('utf-8')).hexdigest()
def dump(value): return json.dumps(value, ensure_ascii=False, separators=(',',':'), allow_nan=False)

def db():
    if 'db' not in g:
        g.db=sqlite3.connect(g.app_db, timeout=10, isolation_level=None)
        g.db.row_factory=sqlite3.Row
        g.db.execute('PRAGMA foreign_keys=ON')
        g.db.execute('PRAGMA busy_timeout=10000')
    return g.db

def fail(message, status=400):
    return jsonify({'error':message}),status

def audit(conn, actor, event, entity, area=None, detail=None):
    conn.execute('INSERT INTO audit(actor_id,area_id,event,entity_id,detail) VALUES(?,?,?,?,?)', (actor,area,event,entity,dump(detail or {})))

def password_ok(pw):
    return isinstance(pw,str) and 12 <= len(pw) <= 256

def bootstrap(conn,email,name,password):
    """Create the first administrator once, from a private local operator action."""
    if conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]: raise ValueError('bootstrap requires an empty user table')
    if not valid_email(email) or not valid_name(name) or not password_ok(password): raise ValueError('invalid bootstrap details')
    ident=uid()
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT INTO users(id,email,display_name,role,password_hash) VALUES(?,?,?,?,?)',(ident,email.lower(),name,'admin',PH.hash(password)))
        audit(conn,ident,'bootstrap',ident)
        conn.commit()
    except Exception:
        conn.rollback(); raise
    return ident

def valid_email(value): return isinstance(value,str) and len(value)<=254 and '@' in value and not any(c.isspace() for c in value)
def valid_name(value): return isinstance(value,str) and 1<=len(value.strip())<=100

def areas_for(conn,user):
    if user['role']=='admin': return [r['id'] for r in conn.execute('SELECT id FROM areas ORDER BY id')]
    return [r['area_id'] for r in conn.execute('SELECT area_id FROM user_areas WHERE user_id=? ORDER BY area_id',(user['id'],))]

def can_area(conn,user,area): return area in areas_for(conn,user)

def auth(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        header=request.headers.get('Authorization','')
        if not header.startswith('Bearer ') or len(header)>256: return fail('Authentication required',401)
        row=db().execute('SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>? AND u.active=1 AND (u.expires_at IS NULL OR u.expires_at>?)',(digest(header[7:]),now(),now())).fetchone()
        if row is None: return fail('Authentication required',401)
        if current_app.config.get('DEMO_READ_ONLY'):
            if row['role']!='eho': return fail('Forbidden',403)
            if request.method in ('GET','HEAD'):
                db().execute('PRAGMA query_only=ON')
        g.user=row
        return fn(*args,**kwargs)
    return wrapped

def manage_target(conn,actor,target):
    if actor['role']=='admin': return True
    if actor['role']!='manager' or target['role']!='staff': return False
    target_areas=set(areas_for(conn,target)); return bool(target_areas) and target_areas.issubset(set(areas_for(conn,actor)))

def create_app(config=None):
    app=Flask(__name__)
    app.config.update(DATABASE=os.environ.get('FOOD_HUB_DB'), ALLOWED_ORIGINS=os.environ.get('FOOD_HUB_ORIGINS',''), MAX_CONTENT_LENGTH=3*1024*1024)
    if config: app.config.update(config)
    path=app.config['DATABASE']
    if not path or not os.path.isabs(path): raise RuntimeError('FOOD_HUB_DB must be an absolute path on a private persistent filesystem')
    if app.config.get('DEMO_READ_ONLY'):
        if app.config.get('PRACTICE_FIXTURE_MODE') or app.config.get('PRACTICE_LOGIN_ALIASES'):
            raise RuntimeError('Demo mode cannot use practice login aliases')
        try:
            with sqlite3.connect(Path(path).as_uri()+'?mode=ro', uri=True) as check:
                marker=check.execute('SELECT marker FROM fictional_demo_marker').fetchall()
            if marker!=[('fictional-only-v1',)]: raise RuntimeError('Invalid fictional demo database marker')
        except sqlite3.Error as exc:
            raise RuntimeError('Demo mode requires a separate fictional demo database') from exc
    conn=sqlite3.connect(path)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.executescript(Path(__file__).with_name('schema.sql').read_text())
    # Additive, restart-safe upgrade for Job 3 databases. Existing rows are never deleted.
    from .migration3c import upgrade
    upgrade(conn)
    from .migration3d import upgrade as upgrade3d
    upgrade3d(conn)
    from .migration3e import upgrade as upgrade3e
    upgrade3e(conn)
    from .migration3f import upgrade as upgrade3f
    upgrade3f(conn)
    from .migration3g import upgrade as upgrade3g
    upgrade3g(conn)
    from .migration3h import upgrade as upgrade3h
    upgrade3h(conn)
    from .migration3i import upgrade as upgrade3i
    upgrade3i(conn)
    from .migration3j import upgrade as upgrade3j
    upgrade3j(conn)
    conn.executemany('INSERT OR IGNORE INTO areas(id,name) VALUES(?,?)',AREAS)
    conn.commit(); conn.close()
    app.config['DUMMY_HASH']=PH.hash(token())
    @app.before_request
    def prepare():
        g.app_db=path
        if request.method=='OPTIONS': return ('',204)
        if app.config.get('DEMO_READ_ONLY') and request.path.startswith('/api/'):
            permitted = (
                request.method in ('GET','HEAD') and request.endpoint in DEMO_GET_ENDPOINTS
                or request.method=='POST' and request.endpoint in ('identity.login','identity.logout')
            )
            if not permitted: return fail('Forbidden',403)
    @app.teardown_appcontext
    def close(_error):
        conn=g.pop('db',None)
        if conn: conn.close()
    @app.after_request
    def headers(response):
        origin=request.headers.get('Origin')
        allowed={o.strip() for o in app.config['ALLOWED_ORIGINS'].split(',') if o.strip()}
        if origin in allowed:
            response.headers['Access-Control-Allow-Origin']=origin
            response.headers['Vary']='Origin'
            response.headers['Access-Control-Allow-Headers']='Authorization, Content-Type'
            response.headers['Access-Control-Allow-Methods']='GET, POST, OPTIONS'
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        return response
    from .identity import identity
    from .operations import operations
    from .central import central
    from .schedules import schedules
    from .management_reports import management_reports
    from .incidents import incidents
    from .accountability import accountability
    from .archives import archives
    from .creamery_batches import creamery_batches
    from .licensing import licensing
    app.register_blueprint(central)
    app.register_blueprint(identity,url_prefix='/api')
    app.register_blueprint(operations,url_prefix='/api')
    app.register_blueprint(schedules,url_prefix='/api')
    app.register_blueprint(management_reports,url_prefix='/api')
    app.register_blueprint(incidents,url_prefix='/api')
    app.register_blueprint(accountability,url_prefix='/api')
    app.register_blueprint(archives,url_prefix='/api')
    app.register_blueprint(creamery_batches,url_prefix='/api')
    app.register_blueprint(licensing,url_prefix='/api')
    return app
