"""Configurable, append-only Creamery makesheet-linked batch records."""
import json
import math
import sqlite3
from datetime import date, datetime

from flask import Blueprint, g, jsonify, request

from .core import audit, auth, can_area, db, dump, fail, uid

creamery_batches = Blueprint('creamery_batches', __name__)
BATCH_STATUSES = {'in_progress', 'on_hold', 'awaiting_review'}
FIELD_TYPES = {'text', 'number', 'temperature', 'ph', 'date', 'time', 'datetime'}


def body():
    value = request.get_json(silent=True)
    return value if isinstance(value, dict) else {}


def allowed(write=False, manage=False):
    if not can_area(db(), g.user, 'creamery'):
        return False
    if manage:
        return g.user['role'] in ('admin', 'manager')
    if write:
        return g.user['role'] in ('admin', 'manager', 'staff')
    return True


def text(value, maximum=1000, required=True):
    return isinstance(value, str) and (not required or bool(value.strip())) and len(value.strip()) <= maximum


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def valid_datetime(value, required=True):
    if not isinstance(value, str):
        return not required and value is None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def valid_date(value):
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def latest_config(conn):
    return conn.execute(
        'SELECT * FROM creamery_batch_configs ORDER BY version DESC LIMIT 1'
    ).fetchone()


def config_values(fields, stages):
    if not isinstance(fields, list) or len(fields) > 100:
        return None
    if not isinstance(stages, list) or len(stages) > 100:
        return None
    seen = set()
    for field in fields:
        if not isinstance(field, dict) or set(field) != {'id', 'label', 'type', 'required'}:
            return None
        ident = field['id']
        if not isinstance(ident, str) or not text(ident, 80) or ident in seen or not text(field['label'], 120):
            return None
        if not isinstance(field['type'], str) or field['type'] not in FIELD_TYPES or not isinstance(field['required'], bool):
            return None
        seen.add(ident)
    seen.clear()
    for stage in stages:
        if not isinstance(stage, dict) or set(stage) != {'id', 'label'}:
            return None
        ident = stage['id']
        if not isinstance(ident, str) or not text(ident, 80) or ident in seen or not text(stage['label'], 120):
            return None
        seen.add(ident)
    return fields, stages


def valid_entries(items, maximum, required_fields, allowed_fields):
    if not isinstance(items, list) or len(items) > maximum:
        return False
    for item in items:
        if not isinstance(item, dict) or not required_fields.issubset(item) or set(item) - allowed_fields:
            return False
    return True


def validate_record(value, config):
    fields = {
        'batch_number', 'product', 'make_date', 'responsible_cheesemaker',
        'milk_source', 'milk_quantity', 'milk_unit', 'milk_intake_reference',
        'measurements', 'additions', 'processing_stages', 'salting',
        'yield', 'maturation_observations', 'deviations', 'corrective_actions',
        'status', 'custom_fields', 'makesheet_reference',
    }
    if not isinstance(value, dict) or set(value) != fields:
        return False
    for key, limit in (
        ('batch_number', 100), ('product', 200), ('responsible_cheesemaker', 200),
        ('milk_source', 300), ('milk_unit', 40), ('milk_intake_reference', 200),
    ):
        if not text(value[key], limit):
            return False
    if not valid_date(value['make_date']) or not number(value['milk_quantity']) or value['milk_quantity'] <= 0:
        return False
    if value['status'] not in BATCH_STATUSES:
        return False
    if not text(value['makesheet_reference'], 500, required=False):
        return False

    measurements = value['measurements']
    if not isinstance(measurements, list) or len(measurements) > 500:
        return False
    for item in measurements:
        if not isinstance(item, dict) or set(item) != {'kind', 'label', 'value', 'unit', 'observed_at'}:
            return False
        if item['kind'] not in ('temperature', 'ph', 'other') or not text(item['label'], 200):
            return False
        if not number(item['value']) or not text(item['unit'], 40) or not valid_datetime(item['observed_at']):
            return False

    additions = value['additions']
    if not isinstance(additions, list) or len(additions) > 200:
        return False
    for item in additions:
        if not isinstance(item, dict) or set(item) != {'name', 'quantity', 'unit', 'observed_at'}:
            return False
        if not text(item['name'], 200) or not number(item['quantity']) or item['quantity'] <= 0:
            return False
        if not text(item['unit'], 40) or not valid_datetime(item['observed_at']):
            return False

    configured_stages = {stage['id'] for stage in json.loads(config['stages'])} if config else set()
    stages = value['processing_stages']
    if not isinstance(stages, list) or len(stages) > 100:
        return False
    seen_stages = set()
    for stage in stages:
        if not isinstance(stage, dict) or set(stage) != {'stage_id', 'status', 'notes', 'started_at', 'completed_at'}:
            return False
        if not isinstance(stage['stage_id'], str):
            return False
        if stage['stage_id'] not in configured_stages or stage['stage_id'] in seen_stages:
            return False
        if stage['status'] not in ('not_started', 'in_progress', 'recorded', 'not_applicable'):
            return False
        if not text(stage['notes'], 2000, required=False):
            return False
        if not valid_datetime(stage['started_at'], required=False) or not valid_datetime(stage['completed_at'], required=False):
            return False
        seen_stages.add(stage['stage_id'])

    salting = value['salting']
    if not isinstance(salting, list) or len(salting) > 100:
        return False
    for item in salting:
        if not isinstance(item, dict) or set(item) != {'method', 'quantity', 'unit', 'observed_at'}:
            return False
        if not text(item['method'], 200) or not number(item['quantity']) or item['quantity'] <= 0:
            return False
        if not text(item['unit'], 40) or not valid_datetime(item['observed_at']):
            return False

    yield_data = value['yield']
    if yield_data is not None and (
        not isinstance(yield_data, dict) or set(yield_data) != {'quantity', 'unit'}
        or not number(yield_data['quantity']) or yield_data['quantity'] < 0
        or not text(yield_data['unit'], 40)
    ):
        return False
    if not valid_entries(value['maturation_observations'], 500, {'observed_at', 'observation'}, {'observed_at', 'observation', 'reference'}):
        return False
    if any(
        not valid_datetime(item['observed_at']) or not text(item['observation'], 2000)
        or ('reference' in item and not text(item['reference'], 500, required=False))
        for item in value['maturation_observations']
    ):
        return False
    if not valid_entries(value['deviations'], 200, {'observed_at', 'description'}, {'observed_at', 'description', 'reference'}):
        return False
    if any(
        not valid_datetime(item['observed_at']) or not text(item['description'], 2000)
        or ('reference' in item and not text(item['reference'], 500, required=False))
        for item in value['deviations']
    ):
        return False
    if not valid_entries(value['corrective_actions'], 200, {'recorded_at', 'action'}, {'recorded_at', 'action', 'linked_deviation'}):
        return False
    if any(
        not valid_datetime(item['recorded_at']) or not text(item['action'], 2000)
        or ('linked_deviation' in item and not text(item['linked_deviation'], 200, required=False))
        for item in value['corrective_actions']
    ):
        return False

    custom_fields = value['custom_fields']
    if not isinstance(custom_fields, dict):
        return False
    definitions = {field['id']: field for field in json.loads(config['fields'])} if config else {}
    if set(custom_fields) - definitions.keys():
        return False
    for ident, definition in definitions.items():
        item = custom_fields.get(ident)
        if definition['required'] and item in (None, ''):
            return False
        if item in (None, ''):
            continue
        if definition['type'] in ('number', 'temperature', 'ph') and not number(item):
            return False
        if definition['type'] == 'date' and not valid_date(item):
            return False
        if definition['type'] == 'datetime' and not valid_datetime(item):
            return False
        if definition['type'] in ('text', 'time') and not text(item, 2000):
            return False
    return True


def read_latest(conn, batch_id):
    return conn.execute(
        'SELECT * FROM creamery_batch_versions WHERE batch_id=? ORDER BY version DESC LIMIT 1',
        (batch_id,),
    ).fetchone()


def create_makesheet_link(conn, batch_id, reference, actor):
    if not reference:
        return
    if conn.execute(
        "SELECT 1 FROM creamery_batch_links WHERE batch_id=? AND link_type='makesheet' AND reference=?",
        (batch_id, reference),
    ).fetchone():
        return
    conn.execute(
        'INSERT INTO creamery_batch_links(id,batch_id,link_type,reference,linked_by) VALUES(?,?,?,?,?)',
        (uid(), batch_id, 'makesheet', reference, actor),
    )


@creamery_batches.get('/areas/creamery/batch-configuration')
@auth
def get_batch_configuration():
    if not allowed():
        return fail('Forbidden', 403)
    rows = db().execute('SELECT * FROM creamery_batch_configs ORDER BY version DESC').fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item['fields'] = json.loads(item['fields'])
        item['stages'] = json.loads(item['stages'])
        result.append(item)
    return jsonify(result)


@creamery_batches.post('/areas/creamery/batch-configuration')
@auth
def create_batch_configuration():
    if not allowed(manage=True):
        return fail('Forbidden', 403)
    data = body()
    if set(data) != {'base_version', 'fields', 'stages', 'change_note'}:
        return fail('Invalid batch configuration')
    values = config_values(data['fields'], data['stages'])
    base = data['base_version']
    if values is None or not isinstance(base, int) or isinstance(base, bool) or not text(data['change_note'], 2000):
        return fail('Invalid batch configuration')
    conn = db()
    conn.execute('BEGIN IMMEDIATE')
    try:
        previous = latest_config(conn)
        version = previous['version'] if previous else 0
        if version != base:
            conn.rollback()
            return fail('Batch configuration changed; refresh before saving', 409)
        ident = uid()
        conn.execute(
            'INSERT INTO creamery_batch_configs(id,version,fields,stages,change_note,created_by) VALUES(?,?,?,?,?,?)',
            (ident, version + 1, dump(values[0]), dump(values[1]), data['change_note'].strip(), g.user['id']),
        )
        audit(conn, g.user['id'], 'creamery_batch_configuration_created', ident, 'creamery',
              {'version': version + 1, 'change_note': data['change_note'].strip()})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Batch configuration changed; refresh before saving', 409)
    return jsonify({'id': ident, 'version': version + 1}), 201


@creamery_batches.get('/areas/creamery/batches')
@auth
def list_batches():
    if not allowed():
        return fail('Forbidden', 403)
    rows = db().execute(
        'SELECT b.id,b.batch_number,b.created_at,v.version,v.record_json,v.recorded_at,u.display_name AS recorded_by '
        'FROM creamery_batches b JOIN creamery_batch_versions v ON v.batch_id=b.id '
        'JOIN users u ON u.id=v.recorded_by '
        'WHERE v.version=(SELECT MAX(v2.version) FROM creamery_batch_versions v2 WHERE v2.batch_id=b.id) '
        'ORDER BY b.created_at DESC,b.id'
    ).fetchall()
    return jsonify([{
        **dict(row),
        'record': json.loads(row['record_json']),
    } for row in rows])


@creamery_batches.get('/areas/creamery/batches/<batch_id>')
@auth
def get_batch(batch_id):
    if not allowed():
        return fail('Forbidden', 403)
    conn = db()
    batch = conn.execute('SELECT * FROM creamery_batches WHERE id=?', (batch_id,)).fetchone()
    if not batch:
        return fail('Batch not found', 404)
    versions = []
    for row in conn.execute(
        'SELECT v.*,u.display_name AS recorded_by_name FROM creamery_batch_versions v '
        'JOIN users u ON u.id=v.recorded_by WHERE v.batch_id=? ORDER BY v.version',
        (batch_id,),
    ):
        item = dict(row)
        item['record'] = json.loads(item.pop('record_json'))
        versions.append(item)
    links = [dict(row) for row in conn.execute(
        'SELECT l.*,u.display_name AS linked_by_name FROM creamery_batch_links l '
        'JOIN users u ON u.id=l.linked_by WHERE l.batch_id=? ORDER BY l.linked_at,l.id',
        (batch_id,),
    )]
    return jsonify({'batch': dict(batch), 'versions': versions, 'links': links})


@creamery_batches.post('/areas/creamery/batches')
@auth
def create_batch():
    if not allowed(write=True):
        return fail('Forbidden', 403)
    data = body()
    conn = db()
    config = latest_config(conn)
    if not validate_record(data, config):
        return fail('Invalid batch record or values not present in the current configuration')
    ident = uid()
    conn.execute('BEGIN IMMEDIATE')
    try:
        latest = latest_config(conn)
        if (latest['id'] if latest else None) != (config['id'] if config else None):
            conn.rollback()
            return fail('Batch configuration changed; refresh and retry', 409)
        conn.execute(
            'INSERT INTO creamery_batches(id,batch_number,created_by) VALUES(?,?,?)',
            (ident, data['batch_number'].strip(), g.user['id']),
        )
        conn.execute(
            'INSERT INTO creamery_batch_versions(id,batch_id,version,config_id,record_json,recorded_by) VALUES(?,?,?,?,?,?)',
            (uid(), ident, 1, config['id'] if config else None, dump(data), g.user['id']),
        )
        create_makesheet_link(conn, ident, data['makesheet_reference'], g.user['id'])
        audit(conn, g.user['id'], 'creamery_batch_created', ident, 'creamery',
              {'batch_number': data['batch_number'].strip(), 'version': 1})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Batch number already exists', 409)
    row = read_latest(conn, ident)
    return jsonify({'id': ident, 'version': 1, 'recorded_at': row['recorded_at']}), 201


@creamery_batches.post('/areas/creamery/batches/<batch_id>/versions')
@auth
def add_batch_version(batch_id):
    if not allowed(write=True):
        return fail('Forbidden', 403)
    data = body()
    if set(data) != {'base_version', 'record'} or not isinstance(data['base_version'], int) or isinstance(data['base_version'], bool):
        return fail('Invalid batch revision')
    conn = db()
    config = latest_config(conn)
    if not validate_record(data['record'], config):
        return fail('Invalid batch record or values not present in the current configuration')
    conn.execute('BEGIN IMMEDIATE')
    try:
        batch = conn.execute('SELECT * FROM creamery_batches WHERE id=?', (batch_id,)).fetchone()
        current = read_latest(conn, batch_id)
        if not batch or not current:
            conn.rollback()
            return fail('Batch not found', 404)
        if current['version'] != data['base_version']:
            conn.rollback()
            return fail('Batch changed; refresh before saving', 409)
        if data['record']['batch_number'].strip() != batch['batch_number']:
            conn.rollback()
            return fail('Batch number is immutable', 409)
        latest = latest_config(conn)
        if (latest['id'] if latest else None) != (config['id'] if config else None):
            conn.rollback()
            return fail('Batch configuration changed; refresh and retry', 409)
        version = current['version'] + 1
        conn.execute(
            'INSERT INTO creamery_batch_versions(id,batch_id,version,config_id,record_json,recorded_by) VALUES(?,?,?,?,?,?)',
            (uid(), batch_id, version, config['id'] if config else None, dump(data['record']), g.user['id']),
        )
        create_makesheet_link(conn, batch_id, data['record']['makesheet_reference'], g.user['id'])
        audit(conn, g.user['id'], 'creamery_batch_version_created', batch_id, 'creamery',
              {'version': version})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Batch changed; refresh before saving', 409)
    row = read_latest(conn, batch_id)
    return jsonify({'id': batch_id, 'version': version, 'recorded_at': row['recorded_at']}), 201


@creamery_batches.post('/areas/creamery/batches/<batch_id>/links')
@auth
def add_batch_link(batch_id):
    if not allowed(write=True):
        return fail('Forbidden', 403)
    data = body()
    if set(data) != {'link_type', 'reference', 'linked_record_id'}:
        return fail('Invalid batch link')
    link_type = data['link_type']
    reference = data['reference']
    linked_record_id = data['linked_record_id']
    if link_type not in ('makesheet', 'sfbb_record', 'inspection_record') or not text(reference, 500):
        return fail('Invalid batch link')
    if linked_record_id is not None and not text(linked_record_id, 200):
        return fail('Invalid linked record')
    if link_type == 'sfbb_record':
        if not linked_record_id or not (
            db().execute('SELECT 1 FROM records WHERE id=? AND area_id=?', (linked_record_id, 'creamery')).fetchone()
            or db().execute('SELECT 1 FROM operational_records WHERE id=? AND area_id=?', (linked_record_id, 'creamery')).fetchone()
        ):
            return fail('Creamery SFBB record not found', 404)
    if link_type == 'inspection_record' and linked_record_id:
        found = db().execute(
            'SELECT 1 FROM pdf_archives WHERE id=? AND area_id=?',
            (linked_record_id, 'creamery'),
        ).fetchone() or db().execute(
            "SELECT 1 FROM records WHERE id=? AND area_id=? AND activity='inspection'",
            (linked_record_id, 'creamery'),
        ).fetchone()
        if not found:
            return fail('Creamery inspection record not found', 404)
    if not db().execute('SELECT 1 FROM creamery_batches WHERE id=?', (batch_id,)).fetchone():
        return fail('Batch not found', 404)
    ident = uid()
    conn = db()
    conn.execute('BEGIN IMMEDIATE')
    try:
        if conn.execute(
            'SELECT 1 FROM creamery_batch_links WHERE batch_id=? AND link_type=? AND reference=?',
            (batch_id, link_type, reference.strip()),
        ).fetchone():
            conn.rollback()
            return fail('This link is already recorded', 409)
        conn.execute(
            'INSERT INTO creamery_batch_links(id,batch_id,link_type,reference,linked_record_id,linked_by) VALUES(?,?,?,?,?,?)',
            (ident, batch_id, link_type, reference.strip(), linked_record_id, g.user['id']),
        )
        audit(conn, g.user['id'], 'creamery_batch_linked', ident, 'creamery',
              {'batch_id': batch_id, 'link_type': link_type, 'reference': reference.strip()})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Batch link changed; refresh and retry', 409)
    return jsonify({'id': ident}), 201
