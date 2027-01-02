"""Bistro Front of House licensing records and versioned policy configuration."""
import json
import re
from datetime import date

from flask import Blueprint, g, jsonify, request

from .core import audit, auth, db, dump, fail, now, uid
from .operations import allowed, body, string

licensing = Blueprint('licensing', __name__)
AREA = 'bistro-foh'
GUIDANCE_URL = 'https://www.gov.uk/government/publications/revised-guidance-issued-under-section-182-of-the-licensing-act-2003'
DEFAULT_CATEGORIES = [
    'Antisocial or disruptive behaviour',
    'Intoxication or refusal of service',
    'Aggressive behaviour',
    'Suspected underage purchase',
    'Police or emergency-service involvement',
    'Other licensing incident',
]


def current_config(conn):
    row = conn.execute(
        'SELECT * FROM licensing_config_versions WHERE area_id=? ORDER BY version DESC LIMIT 1',
        (AREA,),
    ).fetchone()
    if row:
        result = json.loads(row['payload'])
        result.update(version=row['version'], updated_at=row['updated_at'], configured=True)
        return result
    return {
        'premises_licence_conditions': '', 'challenge25_policy': '', 'accepted_id_methods': [],
        'incident_categories': DEFAULT_CATEGORIES, 'escalation_rules': '',
        'training_requirements': '', 'training_review_days': 0, 'retention_days': 0,
        'digital_id_policy': '', 'version': 0, 'configured': False,
    }


def valid_date(value):
    if value is None:
        return True
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def record_view(conn, row):
    result = dict(row)
    result['payload'] = json.loads(result.pop('payload'))
    result['events'] = [dict(event) for event in conn.execute(
        'SELECT actor_name,event_type,status,note,created_at FROM licensing_record_events WHERE record_id=? ORDER BY created_at,id',
        (row['id'],),
    )]
    follow_up_events = [event for event in result['events'] if event['event_type'] == 'follow_up' and event['status']]
    if follow_up_events:
        result['payload']['follow_up_status'] = follow_up_events[-1]['status']
    return result


@licensing.route('/areas/<area>/licensing/configuration', methods=['GET', 'POST'])
@auth
def configuration(area):
    if area != AREA:
        return fail('Not found', 404)
    if request.method == 'GET':
        if not allowed(AREA):
            return fail('Forbidden', 403)
        result = current_config(db())
        result['statutory_guidance'] = GUIDANCE_URL
        return jsonify(result)
    if not allowed(AREA, manage=True):
        return fail('Forbidden', 403)
    data = body()
    keys = {
        'premises_licence_conditions', 'challenge25_policy', 'accepted_id_methods',
        'incident_categories', 'escalation_rules', 'training_requirements',
        'training_review_days', 'retention_days', 'digital_id_policy',
    }
    if set(data) != keys:
        return fail('Invalid licensing configuration')
    for key in ('premises_licence_conditions', 'challenge25_policy', 'escalation_rules',
                'training_requirements', 'digital_id_policy'):
        if not isinstance(data[key], str) or len(data[key]) > 5000:
            return fail('Configuration text is invalid')
    for key, maximum in (('accepted_id_methods', 12), ('incident_categories', 20)):
        value = data[key]
        if (not isinstance(value, list) or len(value) > maximum
                or any(not string(item, 100) for item in value)
                or len({item.strip().casefold() for item in value}) != len(value)):
            return fail(f'{key.replace("_", " ")} must contain unique text values')
    if not data['incident_categories']:
        return fail('At least one incident category is required')
    for key, low, high in (('training_review_days', 0, 3650), ('retention_days', 0, 36500)):
        if isinstance(data[key], bool) or not isinstance(data[key], int) or not low <= data[key] <= high:
            return fail(f'{key.replace("_", " ")} is outside the allowed range')
    conn = db()
    version = current_config(conn)['version'] + 1
    ident = uid()
    stamp = now()
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute(
            'INSERT INTO licensing_config_versions(id,area_id,version,payload,updated_by,updated_at) VALUES(?,?,?,?,?,?)',
            (ident, AREA, version, dump(data), g.user['id'], stamp),
        )
        audit(conn, g.user['id'], 'licensing_configuration_saved', ident, AREA, {'version': version})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return jsonify({'version': version, 'updated_at': stamp}), 201


@licensing.route('/areas/<area>/licensing/records', methods=['GET', 'POST'])
@auth
def register(area):
    if area != AREA:
        return fail('Not found', 404)
    conn = db()
    if request.method == 'GET':
        if not allowed(AREA):
            return fail('Forbidden', 403)
        start = request.args.get('from')
        end = request.args.get('to')
        kind = request.args.get('type')
        query = request.args.get('q', '').strip().casefold()
        if not valid_date(start) or not valid_date(end) or (start and end and start > end):
            return fail('Invalid date filter')
        if kind not in (None, '', 'age_verification', 'licensing_incident') or len(query) > 200:
            return fail('Invalid register filter')
        clauses = ['area_id=?']
        params = [AREA]
        if start:
            clauses.append('occurred_at>=?')
            params.append(start+'T00:00:00.000Z')
        if end:
            clauses.append('occurred_at<=?')
            params.append(end+'T23:59:59.999Z')
        if kind:
            clauses.append('record_type=?')
            params.append(kind)
        rows = conn.execute(
            'SELECT * FROM licensing_records WHERE '+' AND '.join(clauses)+' ORDER BY occurred_at DESC,id', params,
        ).fetchall()
        results = [record_view(conn, row) for row in rows]
        if query:
            results = [row for row in results if query in (row['employee_name']+' '+dump(row['payload'])).casefold()]
        return jsonify(results)

    if not allowed(AREA, write=True) or g.user['role'] == 'eho':
        return fail('Forbidden', 403)
    data = body()
    kind = data.get('record_type')
    config = current_config(conn)
    if kind == 'age_verification':
        required = {'record_type', 'challenge_outcome', 'id_checked', 'verification_method', 'sale_outcome', 'refusal_reason', 'notes'}
        if set(data) != required:
            return fail('Invalid age-verification record')
        outcome = data['challenge_outcome']
        checked = data['id_checked']
        method = data['verification_method']
        sale = data['sale_outcome']
        reason = data['refusal_reason']
        notes = data['notes']
        if outcome not in ('passed', 'failed', 'unable_to_verify') or not isinstance(checked, bool):
            return fail('Choose a valid Challenge 25 outcome and ID check status')
        if sale not in ('completed', 'refused') or not isinstance(reason, str) or len(reason) > 1000 or not isinstance(notes, str) or len(notes) > 2000:
            return fail('Sale outcome, refusal reason or notes are invalid')
        if outcome != 'passed' and sale != 'refused':
            return fail('Failed or unverified Challenge 25 checks must be refused')
        if sale == 'completed' and (not checked or outcome != 'passed'):
            return fail('A sale requires a passed check and verified identification')
        if sale == 'refused' and not string(reason, 1000):
            return fail('A reason is required when the sale is refused')
        if checked:
            if not isinstance(method, str) or method not in config['accepted_id_methods']:
                return fail('Choose an identification method in the approved premises policy')
            if re.search(r'digital|phone|screen|mobile', method, re.I) and not config['digital_id_policy'].strip():
                return fail('Digital identity verification is not configured in the approved policy')
        elif method not in (None, ''):
            return fail('A verification method requires identification to have been checked')
        payload = {key: data[key] for key in required if key != 'record_type'}
    elif kind == 'licensing_incident':
        required = {'record_type', 'category', 'description', 'action_taken', 'management_notified', 'follow_up', 'follow_up_status', 'notes'}
        if set(data) != required or data.get('category') not in config['incident_categories']:
            return fail('Choose a configured incident category and provide all incident fields')
        if (not string(data['description'], 3000) or not string(data['action_taken'], 2000)
                or not isinstance(data['management_notified'], bool)
                or not string(data['follow_up'], 2000)
                or data['follow_up_status'] not in ('outstanding', 'completed')
                or not isinstance(data['notes'], str) or len(data['notes']) > 2000):
            return fail('Incident description, action and follow-up are required')
        payload = {key: data[key] for key in required if key != 'record_type'}
    else:
        return fail('Unknown licensing record type')

    ident = uid()
    stamp = now()
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute(
            'INSERT INTO licensing_records(id,area_id,record_type,reported_by,employee_name,occurred_at,payload,created_at) VALUES(?,?,?,?,?,?,?,?)',
            (ident, AREA, kind, g.user['id'], g.user['display_name'], stamp, dump(payload), stamp),
        )
        audit(conn, g.user['id'], 'licensing_record_created', ident, AREA, {'record_type': kind})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return jsonify({'id': ident, 'record_type': kind, 'occurred_at': stamp}), 201


@licensing.post('/areas/<area>/licensing/records/<ident>/events')
@auth
def add_event(area, ident):
    if area != AREA or not allowed(AREA, manage=True):
        return fail('Forbidden', 403)
    data = body()
    if set(data) != {'event_type', 'note', 'status'} or data['event_type'] not in ('correction', 'follow_up') or not string(data['note'], 2000):
        return fail('A correction or follow-up note is required')
    status = data['status']
    if status not in ('', 'outstanding', 'completed'):
        return fail('Invalid follow-up status')
    conn = db()
    if not conn.execute('SELECT 1 FROM licensing_records WHERE id=? AND area_id=?', (ident, AREA)).fetchone():
        return fail('Not found', 404)
    stamp = now()
    event_id = uid()
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute(
            'INSERT INTO licensing_record_events(id,record_id,actor_id,actor_name,event_type,status,note,created_at) VALUES(?,?,?,?,?,?,?,?)',
            (event_id, ident, g.user['id'], g.user['display_name'], data['event_type'], status, data['note'].strip(), stamp),
        )
        audit(conn, g.user['id'], 'licensing_record_'+data['event_type'], ident, AREA, {'status': status})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return jsonify({'id': event_id, 'created_at': stamp}), 201
