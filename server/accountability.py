"""Area-scoped weekly reviews and explicitly authorized four-weekly reviews."""
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, g, jsonify, request

from .core import AREAS, areas_for, audit, auth, db, dump, fail, now, uid
from .operations import allowed, body, bounds

accountability = Blueprint('accountability', __name__)
UK = ZoneInfo('Europe/London')
AREA_NAMES = dict(AREAS)
REVIEW_ACTION_LIMIT = 40


def overall_officer(conn, user_id):
    row = conn.execute(
        'SELECT officer_name FROM overall_review_authorizations WHERE user_id=?',
        (user_id,),
    ).fetchone()
    return row['officer_name'] if row else None


def current_week_start(asof=None):
    today = (asof or datetime.now(UK)).astimezone(UK).date()
    return today - timedelta(days=today.weekday())


def parse_period_start(value, weeks):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return None
    try:
        start = date.fromisoformat(value)
    except ValueError:
        return None
    end = start + timedelta(days=weeks * 7 - 1)
    if start.weekday() != 0 or end >= current_week_start():
        return None
    return start, end


def period_timestamps(start, end):
    return bounds(start.isoformat(), end.isoformat())


def _decode_actions(actions):
    return [
        {
            'action_id': row['action_id'],
            'area_id': row['area_id'],
            'area_name': AREA_NAMES.get(row['area_id'], 'All areas'),
            'description': row['description'],
            'status': row['status'],
            'actor_name': row['actor_name'],
            'source_type': row['source_type'],
            'source_review_id': row['source_review_id'],
            'created_at': row['created_at'],
        }
        for row in actions
    ]


def open_actions(conn, areas=None, include_global=False):
    sql = '''
        SELECT e.* FROM review_action_events e
        WHERE e.id=(SELECT MAX(latest.id) FROM review_action_events latest WHERE latest.action_id=e.action_id)
          AND e.status='open'
    '''
    args = []
    if areas is not None:
        if not areas:
            return []
        placeholders = ','.join('?' for _ in areas)
        if include_global:
            sql += f' AND (e.area_id IS NULL OR e.area_id IN ({placeholders}))'
        else:
            sql += f' AND e.area_id IN ({placeholders})'
        args.extend(areas)
    return _decode_actions(conn.execute(sql + ' ORDER BY e.id', args).fetchall())


def _validate_submission(data, period_field):
    expected = {period_field, 'comments', 'outstanding_actions', 'completed_action_ids', 'acknowledge_outstanding'}
    comments = data.get('comments')
    actions = data.get('outstanding_actions')
    completed = data.get('completed_action_ids')
    acknowledge = data.get('acknowledge_outstanding')
    if (
        set(data) != expected
        or not isinstance(comments, str)
        or not 1 <= len(comments.strip()) <= 4000
        or not isinstance(actions, list)
        or len(actions) > REVIEW_ACTION_LIMIT
        or any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 2000 for item in actions)
        or not isinstance(completed, list)
        or any(not isinstance(item, str) or len(item) > 100 for item in completed)
        or len(set(completed)) != len(completed)
        or not isinstance(acknowledge, bool)
    ):
        return None
    return comments.strip(), [item.strip() for item in actions], completed, acknowledge


def _window_summary(conn, area, start, end, asof):
    from .incidents import incident_view
    from .management_reports import snapshot_area, stamp

    start_ts, end_ts = period_timestamps(start, end)
    cutoff = stamp(asof)
    days = []
    completion = {
        category: {'COMPLETE': 0, 'INCOMPLETE': 0, 'OVERDUE': 0, 'CLOSED': 0, 'TIME_UNAVAILABLE': 0, 'NOT APPLICABLE': 0}
        for category in ('opening', 'afternoon', 'closing')
    }
    incomplete_checks = []
    day = start
    while day <= end:
        snapshot = snapshot_area(conn, area, day, asof)
        categories = snapshot['categories']
        for category, status in categories.items():
            if category not in completion:
                continue
            completion[category][status] = completion[category].get(status, 0) + 1
            if status in ('INCOMPLETE', 'OVERDUE', 'TIME_UNAVAILABLE'):
                incomplete_checks.append({
                    'date': day.isoformat(),
                    'category': category,
                    'status': status,
                })
        for task in snapshot['tasks']:
            if task['status'] in ('INCOMPLETE', 'OVERDUE', 'TIME_UNAVAILABLE'):
                incomplete_checks.append({
                    'date': day.isoformat(),
                    'category': task['category'],
                    'status': task['status'],
                    'task_id': task['id'],
                    'title': task['title'],
                })
        days.append({
            'date': day.isoformat(),
            'closed': snapshot['closed'],
            'categories': categories,
            'tasks': snapshot['tasks'],
        })
        day += timedelta(days=1)

    rows = conn.execute(
        'SELECT * FROM records WHERE area_id=? AND submitted_at>=? AND submitted_at<? AND submitted_at<=? ORDER BY submitted_at,id',
        (area, start_ts, end_ts, cutoff),
    ).fetchall()
    exceptions = []
    corrective_actions = []
    temperature_exceptions = []
    for row in rows:
        data = json.loads(row['data'])
        if row['passed'] or row['activity'] == 'diary_signoff':
            continue
        exception = data.get('exception') if isinstance(data, dict) else None
        description = (
            exception.get('problem') if isinstance(exception, dict)
            else data.get('problem') if isinstance(data, dict)
            else None
        )
        follow_up = exception.get('follow_up_status') if isinstance(exception, dict) else data.get('follow_up_status')
        item = {
            'record_id': row['id'],
            'activity': row['activity'],
            'submitted_at': row['submitted_at'],
            'display_name': row['display_name'],
            'equipment': data.get('equipment_name_at_reading') or data.get('task_snapshot', {}).get('title'),
            'temperature_c': data.get('temperature_c'),
            'problem': description or 'Failed check; review original record',
            'corrective_action': row['corrective_action'],
            'follow_up_status': follow_up or 'not recorded',
            'status': 'completed' if follow_up == 'completed' else 'outstanding',
        }
        exceptions.append(item)
        if item['status'] == 'outstanding':
            corrective_actions.append(item)
        if row['activity'] == 'temperature':
            temperature_exceptions.append(item)

    unresolved_incidents = []
    for incident in conn.execute(
        'SELECT * FROM incidents WHERE area_id=? AND reported_at<=? ORDER BY reported_at,id',
        (area, cutoff),
    ).fetchall():
        state = incident_view(conn, incident, cutoff)
        if state and state['status'] not in ('RESOLVED', 'CLOSED'):
            unresolved_incidents.append(state)

    procedure_changes = []
    for row in conn.execute(
        'SELECT id,kind,version,change_note,created_by,created_at FROM checklist_versions WHERE area_id=? AND created_at>=? AND created_at<? AND created_at<=? ORDER BY created_at,id',
        (area, start_ts, end_ts, cutoff),
    ):
        procedure_changes.append({
            'source': 'checklist',
            'entity': row['kind'],
            'version': row['version'],
            'change': row['change_note'],
            'actor_id': row['created_by'],
            'created_at': row['created_at'],
        })
    for row in conn.execute(
        'SELECT id,entity_type,entity_id,version,reason,proposer_id,approver_id,effective_at FROM configuration_versions WHERE area_id=? AND effective_at>=? AND effective_at<? AND effective_at<=? ORDER BY effective_at,id',
        (area, start_ts, end_ts, cutoff),
    ):
        procedure_changes.append({
            'source': 'approved_configuration',
            'entity': row['entity_type'],
            'entity_id': row['entity_id'],
            'version': row['version'],
            'change': row['reason'],
            'proposer_id': row['proposer_id'],
            'approver_id': row['approver_id'],
            'created_at': row['effective_at'],
        })
    for row in conn.execute(
        "SELECT event,entity_id,detail,actor_id,created_at FROM audit WHERE area_id=? AND created_at>=? AND created_at<? AND created_at<=? AND (event LIKE '%edited%' OR event LIKE '%schedule%' OR event='checklist_published') ORDER BY created_at,id",
        (area, start_ts, end_ts, cutoff),
    ):
        procedure_changes.append({
            'source': 'audit',
            'entity': row['event'],
            'entity_id': row['entity_id'],
            'change': json.loads(row['detail']),
            'actor_id': row['actor_id'],
            'created_at': row['created_at'],
        })

    temperature_readings = []
    for row in conn.execute(
        "SELECT * FROM records WHERE area_id=? AND activity='temperature' AND submitted_at>=? AND submitted_at<? AND submitted_at<=? ORDER BY submitted_at,id",
        (area, start_ts, end_ts, cutoff),
    ).fetchall():
        data = json.loads(row['data'])
        temperature_readings.append({
            'record_id': row['id'],
            'submitted_at': row['submitted_at'],
            'display_name': row['display_name'],
            'equipment_id': data.get('equipment_id'),
            'equipment': data.get('equipment_name_at_reading') or data.get('equipment_id'),
            'temperature_c': data.get('temperature_c'),
            'limits_at_reading': data.get('limits_at_reading'),
            'passed': bool(row['passed']),
            'corrective_action': row['corrective_action'],
        })

    equipment_readings = {}
    for item in conn.execute(
        "SELECT id,name,min_c,max_c,monitoring_frequency FROM equipment WHERE area_id=? ORDER BY name",
        (area,),
    ).fetchall():
        equipment_readings[item['id']] = {
            'equipment_id': item['id'],
            'equipment': item['name'],
            'monitoring_frequency': item['monitoring_frequency'],
            'current_limits': {'min_c': item['min_c'], 'max_c': item['max_c']},
        }

    findings = [
        {'kind': 'incomplete_check', **item}
        for item in incomplete_checks
    ]
    findings.extend(
        {'kind': 'unresolved_exception', **item}
        for item in exceptions if item['status'] == 'outstanding'
    )
    findings.extend(
        {'kind': 'unresolved_incident', 'id': incident['id'], 'category': incident['category'], 'status': incident['status']}
        for incident in unresolved_incidents
    )
    return {
        'area': area,
        'area_name': AREA_NAMES.get(area, area),
        'period_start': start.isoformat(),
        'period_end': end.isoformat(),
        'completion_summary': completion,
        'daily_completion': days,
        'incomplete_checks': incomplete_checks,
        'exceptions': exceptions,
        'outstanding_corrective_actions': corrective_actions,
        'temperature_exceptions': temperature_exceptions,
        'temperature_readings': temperature_readings,
        'equipment_readings': list(equipment_readings.values()),
        'unresolved_incidents': unresolved_incidents,
        'procedure_changes': procedure_changes,
        'findings': findings,
    }


def _four_week_summary(conn, start, end, asof):
    areas = [
        _window_summary(conn, area, start, end, asof)
        for area, _name in AREAS
    ]
    overdue_weekly_reviews = []
    week_start = start
    cutoff = asof.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    while week_start <= end:
        week_end = week_start + timedelta(days=6)
        for area, _name in AREAS:
            row = conn.execute(
                'SELECT id,status,reviewer_name,submitted_at FROM weekly_reviews WHERE area_id=? AND week_start=? AND submitted_at<=? ORDER BY submitted_at DESC,id DESC LIMIT 1',
                (area, week_start.isoformat(), cutoff),
            ).fetchone()
            if not row:
                overdue_weekly_reviews.append({
                    'area': area,
                    'area_name': AREA_NAMES[area],
                    'week_start': week_start.isoformat(),
                    'week_end': week_end.isoformat(),
                    'status': 'OVERDUE',
                })
            else:
                overdue_weekly_reviews.append({
                    'area': area,
                    'area_name': AREA_NAMES[area],
                    'week_start': week_start.isoformat(),
                    'week_end': week_end.isoformat(),
                    'status': row['status'].upper(),
                    'review_id': row['id'],
                    'reviewer_name': row['reviewer_name'],
                    'submitted_at': row['submitted_at'],
                })
        week_start += timedelta(days=7)
    action_list = open_actions(conn, list(AREA_NAMES), include_global=True)
    findings = [
        {'kind': 'area_finding', 'area': area['area'], **finding}
        for area in areas for finding in area['findings']
    ]
    findings.extend(
        {'kind': 'overdue_weekly_review', **review}
        for review in overdue_weekly_reviews if review['status'] == 'OVERDUE'
    )
    return {
        'period_start': start.isoformat(),
        'period_end': end.isoformat(),
        'completion_by_area': [
            {'area': area['area'], 'area_name': area['area_name'], 'completion_summary': area['completion_summary']}
            for area in areas
        ],
        'areas': areas,
        'overdue_weekly_reviews': overdue_weekly_reviews,
        'outstanding_management_actions': action_list,
        'findings': findings,
    }


def _review_history(rows):
    history = []
    for row in rows:
        item = dict(row)
        item['summary'] = json.loads(item.pop('summary_json'))
        history.append(item)
    return history


def _apply_review_actions(conn, actor, action_names, completed_ids, areas, source_type, review_id, stamp):
    allowed_areas = set(areas)
    active = {
        item['action_id']: item
        for item in open_actions(conn, areas, include_global=source_type == 'four_weekly')
    }
    if any(action_id not in active for action_id in completed_ids):
        return None
    for action_id in completed_ids:
        item = active[action_id]
        conn.execute(
            'INSERT INTO review_action_events(action_id,area_id,description,status,actor_id,actor_name,source_type,source_review_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
            (action_id, item['area_id'], item['description'], 'completed', actor['id'], actor['display_name'], source_type, review_id, stamp),
        )
    for description in action_names:
        conn.execute(
            'INSERT INTO review_action_events(action_id,area_id,description,status,actor_id,actor_name,source_type,source_review_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
            (uid(), next(iter(allowed_areas)) if len(allowed_areas) == 1 else None, description, 'open', actor['id'], actor['display_name'], source_type, review_id, stamp),
        )
    return open_actions(conn, areas, include_global=source_type == 'four_weekly')


def _store_review(conn, review_type, review_id, actor, comments, summary, actions, acknowledge, submitted_at):
    open_items = summary['outstanding_management_actions']
    has_findings = bool(summary['findings'])
    if has_findings and (not acknowledge or (not actions and not open_items)):
        return None, 'Review findings need explicit acknowledgement and an outstanding management action.'
    status = 'reviewed_with_outstanding' if has_findings or open_items else 'reviewed'
    summary['review_status'] = status
    if review_type == 'weekly':
        conn.execute(
            'INSERT INTO weekly_reviews(id,area_id,week_start,week_end,reviewer_id,reviewer_name,submitted_at,comments,status,summary_json) VALUES(?,?,?,?,?,?,?,?,?,?)',
            (review_id, summary['area'], summary['period_start'], summary['period_end'], actor['id'], actor['display_name'], submitted_at, comments, status, dump(summary)),
        )
    else:
        conn.execute(
            'INSERT INTO four_weekly_reviews(id,period_start,period_end,reviewer_id,reviewer_name,officer_name,submitted_at,comments,status,summary_json) VALUES(?,?,?,?,?,?,?,?,?,?)',
            (review_id, summary['period_start'], summary['period_end'], actor['id'], actor['display_name'], overall_officer(conn, actor['id']), submitted_at, comments, status, dump(summary)),
        )
    return status, None


@accountability.route('/areas/<area>/weekly-reviews', methods=['GET', 'POST'])
@auth
def weekly_reviews(area):
    demo_view = current_app.config.get('DEMO_READ_ONLY') and request.method == 'GET'
    if area not in AREA_NAMES or not allowed(area, manage=not demo_view):
        return fail('Authorised area manager required', 403)
    conn = db()
    if request.method == 'GET':
        parsed = parse_period_start(request.args.get('week_start'), 1)
        if not parsed:
            return fail('Choose the Monday of a completed UK calendar week.')
        start, end = parsed
        summary = _window_summary(conn, area, start, end, datetime.now(timezone.utc))
        summary['outstanding_management_actions'] = open_actions(conn, [area])
        history = _review_history(conn.execute(
            'SELECT * FROM weekly_reviews WHERE area_id=? AND week_start=? ORDER BY submitted_at DESC,id DESC LIMIT 100',
            (area, start.isoformat()),
        ).fetchall())
        return jsonify({'summary': summary, 'history': history})

    data = body()
    validated = _validate_submission(data, 'week_start')
    if not validated:
        return fail('Invalid weekly review submission.')
    parsed = parse_period_start(data['week_start'], 1)
    if not parsed:
        return fail('Choose the Monday of a completed UK calendar week.')
    start, end = parsed
    comments, actions, completed_ids, acknowledge = validated
    review_id = uid()
    stamp = now()
    conn.execute('BEGIN IMMEDIATE')
    try:
        summary = _window_summary(conn, area, start, end, datetime.now(timezone.utc))
        updated_actions = _apply_review_actions(conn, g.user, actions, completed_ids, [area], 'weekly', review_id, stamp)
        if updated_actions is None:
            conn.rollback()
            return fail('One or more management actions are no longer open. Refresh the review.', 409)
        summary['outstanding_management_actions'] = updated_actions
        status, error = _store_review(conn, 'weekly', review_id, g.user, comments, summary, actions, acknowledge, stamp)
        if error:
            conn.rollback()
            return fail(error, 409)
        audit(conn, g.user['id'], 'weekly_review_submitted', review_id, area, {'week_start': start.isoformat(), 'status': status})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    row = conn.execute('SELECT submitted_at FROM weekly_reviews WHERE id=?', (review_id,)).fetchone()
    return jsonify({'id': review_id, 'submitted_at': row['submitted_at'], 'status': status, 'summary': summary}), 201


@accountability.route('/four-weekly-reviews', methods=['GET', 'POST'])
@auth
def four_weekly_reviews():
    conn = db()
    officer = overall_officer(conn, g.user['id'])
    demo_view = current_app.config.get('DEMO_READ_ONLY') and request.method == 'GET'
    if demo_view and set(areas_for(conn, g.user)) != set(AREA_NAMES):
        return fail('Access to all areas is required.', 403)
    if not officer and not demo_view:
        return fail('Only an explicitly authorized Daniel or Laura account may complete the overall review.', 403)

    if request.method == 'GET':
        parsed = parse_period_start(request.args.get('period_start'), 4)
        if not parsed:
            return fail('Choose the Monday starting four completed UK calendar weeks.')
        start, end = parsed
        summary = _four_week_summary(conn, start, end, datetime.now(timezone.utc))
        history = _review_history(conn.execute(
            'SELECT * FROM four_weekly_reviews WHERE period_start=? ORDER BY submitted_at DESC,id DESC LIMIT 100',
            (start.isoformat(),),
        ).fetchall())
        return jsonify({'summary': summary, 'history': history, 'officer_name': officer or 'Read-only demonstration'})

    data = body()
    validated = _validate_submission(data, 'period_start')
    if not validated:
        return fail('Invalid four-weekly review submission.')
    parsed = parse_period_start(data['period_start'], 4)
    if not parsed:
        return fail('Choose the Monday starting four completed UK calendar weeks.')
    start, end = parsed
    comments, actions, completed_ids, acknowledge = validated
    review_id = uid()
    stamp = now()
    conn.execute('BEGIN IMMEDIATE')
    try:
        officer = overall_officer(conn, g.user['id'])
        if not officer:
            conn.rollback()
            return fail('Only an explicitly authorized Daniel or Laura account may complete the overall review.', 403)
        summary = _four_week_summary(conn, start, end, datetime.now(timezone.utc))
        updated_actions = _apply_review_actions(conn, g.user, actions, completed_ids, list(AREA_NAMES), 'four_weekly', review_id, stamp)
        if updated_actions is None:
            conn.rollback()
            return fail('One or more management actions are no longer open. Refresh the review.', 409)
        summary['outstanding_management_actions'] = updated_actions
        status, error = _store_review(conn, 'four_weekly', review_id, g.user, comments, summary, actions, acknowledge, stamp)
        if error:
            conn.rollback()
            return fail(error, 409)
        audit(conn, g.user['id'], 'four_weekly_review_submitted', review_id, detail={'period_start': start.isoformat(), 'period_end': end.isoformat(), 'officer_name': officer, 'status': status})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    row = conn.execute('SELECT submitted_at FROM four_weekly_reviews WHERE id=?', (review_id,)).fetchone()
    return jsonify({'id': review_id, 'submitted_at': row['submitted_at'], 'officer_name': officer, 'status': status, 'summary': summary}), 201


@accountability.route('/overall-review/officers', methods=['GET', 'POST'])
@auth
def officer_authorizations():
    if g.user['role'] != 'admin':
        return fail('Only an owner may manage overall-review authorization.', 403)
    conn = db()
    if request.method == 'GET':
        return jsonify([dict(row) for row in conn.execute(
            'SELECT a.officer_name,a.user_id,u.email,u.display_name,u.active,a.authorized_by,a.authorized_at FROM overall_review_authorizations a JOIN users u ON u.id=a.user_id ORDER BY a.officer_name'
        )])

    data = body()
    if set(data) != {'officer_name', 'user_id'} or data.get('officer_name') not in ('Daniel', 'Laura') or not isinstance(data.get('user_id'), str):
        return fail('Choose Daniel or Laura and an active individual account.')
    user = conn.execute('SELECT * FROM users WHERE id=? AND active=1', (data['user_id'],)).fetchone()
    if (
        not user or user['role'] == 'eho'
        or (user['expires_at'] and user['expires_at'] <= now())
    ):
        return fail('Choose an active staff, manager, or owner account.')
    stamp = now()
    conn.execute('BEGIN IMMEDIATE')
    try:
        if conn.execute(
            'SELECT 1 FROM overall_review_authorizations WHERE officer_name=? OR user_id=?',
            (data['officer_name'], user['id']),
        ).fetchone():
            conn.rollback()
            return fail('That officer or account is already authorized; revoke the existing grant first.', 409)
        conn.execute(
            'INSERT INTO overall_review_authorizations(officer_name,user_id,authorized_by,authorized_at) VALUES(?,?,?,?)',
            (data['officer_name'], user['id'], g.user['id'], stamp),
        )
        conn.execute(
            'INSERT INTO overall_review_authorization_history(officer_name,user_id,action,actor_id,actor_name,created_at) VALUES(?,?,?,?,?,?)',
            (data['officer_name'], user['id'], 'authorized', g.user['id'], g.user['display_name'], stamp),
        )
        audit(conn, g.user['id'], 'overall_review_officer_authorized', user['id'], detail={'officer_name': data['officer_name']})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('That officer or account is already authorized.', 409)
    except Exception:
        conn.rollback()
        raise
    return jsonify({'officer_name': data['officer_name'], 'user_id': user['id'], 'authorized_at': stamp}), 201


@accountability.delete('/overall-review/officers/<officer_name>')
@auth
def revoke_officer_authorization(officer_name):
    if g.user['role'] != 'admin':
        return fail('Only an owner may manage overall-review authorization.', 403)
    if officer_name not in ('Daniel', 'Laura'):
        return fail('Choose Daniel or Laura.')
    conn = db()
    conn.execute('BEGIN IMMEDIATE')
    try:
        row = conn.execute('SELECT * FROM overall_review_authorizations WHERE officer_name=?', (officer_name,)).fetchone()
        if not row:
            conn.rollback()
            return fail('Authorization not found.', 404)
        stamp = now()
        conn.execute('DELETE FROM overall_review_authorizations WHERE officer_name=?', (officer_name,))
        conn.execute(
            'INSERT INTO overall_review_authorization_history(officer_name,user_id,action,actor_id,actor_name,created_at) VALUES(?,?,?,?,?,?)',
            (officer_name, row['user_id'], 'revoked', g.user['id'], g.user['display_name'], stamp),
        )
        audit(conn, g.user['id'], 'overall_review_officer_revoked', row['user_id'], detail={'officer_name': officer_name})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return ('', 204)
