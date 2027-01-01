"""Synthetic tests for weekly and four-weekly accountability reviews."""
import json
import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

pytest_plugins = ('server.tests.test_backend',)

from server.tests.test_backend import headers, create_checklist, create_equipment

UK = ZoneInfo('Europe/London')


def prior_week_start():
    today = datetime.now(UK).date()
    current_monday = today - timedelta(days=today.weekday())
    return current_monday - timedelta(days=7)


def prior_four_week_start():
    today = datetime.now(UK).date()
    current_monday = today - timedelta(days=today.weekday())
    return current_monday - timedelta(days=28)


def review_payload(period_field, start, *, acknowledge=False, actions=None, completed=None):
    return {
        period_field: start.isoformat(),
        'comments': 'Synthetic review notes',
        'outstanding_actions': actions or [],
        'completed_action_ids': completed or [],
        'acknowledge_outstanding': acknowledge,
    }


def test_weekly_review_is_area_scoped_append_only_and_requires_explicit_actions(ctx):
    client, manager, staff, admin = (
        ctx['client'], ctx['tokens']['manager'], ctx['tokens']['staff'], ctx['admin'],
    )
    create_checklist(client, manager, admin)
    con = sqlite3.connect(ctx['path'])
    records_before_review = con.execute('SELECT COUNT(*) FROM records').fetchone()[0]
    con.close()
    start = prior_week_start()
    url = f'/api/areas/bistro-foh/weekly-reviews?week_start={start.isoformat()}'

    assert client.get(url, headers=headers(staff)).status_code == 403
    assert client.get(url.replace('bistro-foh', 'creamery'), headers=headers(manager)).status_code == 403
    current_week = start + timedelta(days=7)
    invalid = client.get(
        f'/api/areas/bistro-foh/weekly-reviews?week_start={current_week.isoformat()}',
        headers=headers(manager),
    )
    assert invalid.status_code == 400

    response = client.get(url, headers=headers(manager))
    assert response.status_code == 200
    summary = response.json['summary']
    assert summary['period_end'] == (start + timedelta(days=6)).isoformat()
    assert any(item['category'] == 'opening' for item in summary['incomplete_checks'])

    denied = client.post(
        '/api/areas/bistro-foh/weekly-reviews',
        headers=headers(manager),
        json=review_payload('week_start', start),
    )
    assert denied.status_code == 409
    assert 'explicit acknowledgement' in denied.json['error']

    saved = client.post(
        '/api/areas/bistro-foh/weekly-reviews',
        headers=headers(manager),
        json=review_payload(
            'week_start', start, acknowledge=True,
            actions=['Complete the missed fictional opening checks.'],
        ),
    )
    assert saved.status_code == 201
    assert saved.json['status'] == 'reviewed_with_outstanding'
    assert saved.json['summary']['outstanding_management_actions'][0]['description'].startswith('Complete')

    history = client.get(url, headers=headers(manager)).json['history']
    con = sqlite3.connect(ctx['path'])
    assert con.execute('SELECT COUNT(*) FROM records').fetchone()[0] == records_before_review
    con.close()
    assert len(history) == 1
    assert history[0]['reviewer_name'] == 'Synthetic manager'
    assert history[0]['summary']['findings']
    con = sqlite3.connect(ctx['path'])
    with pytest.raises(sqlite3.IntegrityError):
        con.execute('UPDATE weekly_reviews SET comments=? WHERE id=?', ('changed', saved.json['id']))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute('DELETE FROM weekly_reviews WHERE id=?', (saved.json['id'],))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE review_action_events SET status='completed' WHERE action_id=?", (
            history[0]['summary']['outstanding_management_actions'][0]['action_id'],
        ))
    con.close()


def test_only_explicitly_authorized_officer_can_submit_four_week_review(ctx):
    client, manager, staff, admin = (
        ctx['client'], ctx['tokens']['manager'], ctx['tokens']['staff'], ctx['admin'],
    )
    start = prior_four_week_start()
    url = f'/api/four-weekly-reviews?period_start={start.isoformat()}'
    assert client.get(url, headers=headers(admin)).status_code == 403
    assert client.post(
        '/api/overall-review/officers',
        headers=headers(manager),
        json={'officer_name': 'Daniel', 'user_id': ctx['users']['manager']},
    ).status_code == 403

    grant = client.post(
        '/api/overall-review/officers',
        headers=headers(admin),
        json={'officer_name': 'Daniel', 'user_id': ctx['users']['manager']},
    )
    assert grant.status_code == 201
    assert client.get(url, headers=headers(manager)).status_code == 200
    assert client.get(url, headers=headers(staff)).status_code == 403

    report = client.get(url, headers=headers(manager)).json
    summary = report['summary']
    assert report['officer_name'] == 'Daniel'
    assert len(summary['areas']) == 4
    assert len(summary['overdue_weekly_reviews']) == 16
    assert all(item['status'] == 'OVERDUE' for item in summary['overdue_weekly_reviews'])

    denied = client.post(
        '/api/four-weekly-reviews',
        headers=headers(manager),
        json=review_payload('period_start', start),
    )
    assert denied.status_code == 409
    assert 'explicit acknowledgement' in denied.json['error']

    con = sqlite3.connect(ctx['path'])
    records_before_overall_review = con.execute('SELECT COUNT(*) FROM records').fetchone()[0]
    con.close()
    saved = client.post(
        '/api/four-weekly-reviews',
        headers=headers(manager),
        json=review_payload(
            'period_start', start, acknowledge=True,
            actions=['Assign managers to complete the four missing weekly reviews.'],
        ),
    )
    assert saved.status_code == 201
    assert saved.json['officer_name'] == 'Daniel'
    assert saved.json['status'] == 'reviewed_with_outstanding'
    assert len(saved.json['summary']['completion_by_area']) == 4
    assert len(saved.json['summary']['outstanding_management_actions']) == 1

    con = sqlite3.connect(ctx['path'])
    with pytest.raises(sqlite3.IntegrityError):
        con.execute('DELETE FROM four_weekly_reviews WHERE id=?', (saved.json['id'],))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute('DELETE FROM overall_review_authorization_history')
    con.close()

    assert client.delete(
        '/api/overall-review/officers/Daniel', headers=headers(admin),
    ).status_code == 204
    assert client.get(url, headers=headers(manager)).status_code == 403
    history = client.get('/api/overall-review/officers', headers=headers(admin))
    assert history.status_code == 200 and history.json == []
    con = sqlite3.connect(ctx['path'])
    events = con.execute(
        'SELECT action FROM overall_review_authorization_history ORDER BY id',
    ).fetchall()
    review = con.execute(
        'SELECT reviewer_name,officer_name,status,summary_json FROM four_weekly_reviews WHERE id=?',
        (saved.json['id'],),
    ).fetchone()
    assert con.execute('SELECT COUNT(*) FROM records').fetchone()[0] == records_before_overall_review
    con.close()
    assert events == [('authorized',), ('revoked',)]
    assert review[:3] == ('Synthetic manager', 'Daniel', 'reviewed_with_outstanding')
    assert json.loads(review[3])['overdue_weekly_reviews']


def test_four_week_period_must_be_four_completed_uk_weeks(ctx):
    client, manager, admin = ctx['client'], ctx['tokens']['manager'], ctx['admin']
    grant = client.post(
        '/api/overall-review/officers',
        headers=headers(admin),
        json={'officer_name': 'Laura', 'user_id': ctx['users']['manager']},
    )
    assert grant.status_code == 201
    current_monday = prior_week_start() + timedelta(days=7)
    invalid = client.get(
        f'/api/four-weekly-reviews?period_start={current_monday.isoformat()}',
        headers=headers(manager),
    )
    assert invalid.status_code == 400
    non_monday = prior_four_week_start() + timedelta(days=1)
    invalid = client.get(
        f'/api/four-weekly-reviews?period_start={non_monday.isoformat()}',
        headers=headers(manager),
    )
    assert invalid.status_code == 400


def test_review_snapshot_covers_temperature_exceptions_incidents_and_procedure_changes(ctx):
    client, manager, staff, admin = (
        ctx['client'], ctx['tokens']['manager'], ctx['tokens']['staff'], ctx['admin'],
    )
    start = prior_week_start()
    equipment = create_equipment(
        client, 'bistro-foh', manager, admin,
        {'name': 'Synthetic review fridge', 'min_c': 0, 'max_c': 5},
    )
    record_id = 'synthetic-historical-temperature-exception'
    timestamp = f'{start.isoformat()}T10:00:00.000Z'
    con = sqlite3.connect(ctx['path'])
    con.execute(
        'INSERT INTO records(id,area_id,activity,user_id,display_name,submitted_at,passed,corrective_action,equipment_id,data) VALUES(?,?,?,?,?,?,?,?,?,?)',
        (record_id, 'bistro-foh', 'temperature', ctx['users']['staff'], 'Synthetic staff', timestamp, 0,
         'Move the fictional product and recheck.', equipment.json['id'],
         json.dumps({'equipment_name_at_reading': 'Synthetic review fridge', 'temperature_c': 8})),
    )
    con.execute(
        'INSERT INTO checklist_versions(id,area_id,kind,version,questions,change_note,created_by,created_at) VALUES(?,?,?,?,?,?,?,?)',
        ('synthetic-historical-procedure', 'bistro-foh', 'closing', 1, '[]',
         'Fictional procedure update', ctx['users']['manager'], f'{start.isoformat()}T11:00:00.000Z'),
    )
    con.commit()
    con.close()

    incident = client.post(
        '/api/areas/bistro-foh/incidents',
        headers=headers(staff),
        json={
            'category': 'Fictional incident',
            'description': 'Synthetic unresolved incident for review.',
            'corrective_action': 'Isolate the fictional item.',
        },
    )
    assert incident.status_code == 201

    response = client.get(
        f'/api/areas/bistro-foh/weekly-reviews?week_start={start.isoformat()}',
        headers=headers(manager),
    )
    assert response.status_code == 200
    summary = response.json['summary']
    assert summary['temperature_exceptions'][0]['equipment'] == 'Synthetic review fridge'
    assert summary['outstanding_corrective_actions'][0]['record_id'] == record_id
    assert summary['unresolved_incidents'][0]['id'] == incident.json['id']
    assert any(item['change'] == 'Fictional procedure update' for item in summary['procedure_changes'])


def test_failed_record_captures_independent_urgent_alert_even_when_routine_alerts_are_disabled(ctx):
    client, manager, staff, admin = (
        ctx['client'], ctx['tokens']['manager'], ctx['tokens']['staff'], ctx['admin'],
    )
    rules = client.post(
        '/api/areas/bistro-foh/notification-rules',
        headers=headers(manager),
        json={'enabled': False, 'morning_time': '10:00', 'afternoon_time': '15:00', 'extra_recipients': []},
    )
    assert rules.status_code == 204
    equipment = create_equipment(
        client, 'bistro-foh', manager, admin,
        {'name': 'Synthetic alert fridge', 'min_c': 0, 'max_c': 5},
    )
    saved = client.post(
        '/api/areas/bistro-foh/records',
        headers=headers(staff),
        json={
            'activity': 'temperature',
            'data': {'equipment_id': equipment.json['id'], 'temperature_c': 8},
            'corrective_action': 'Move the fictional product and recheck.',
        },
    )
    assert saved.status_code == 201 and saved.json['passed'] is False
    alerts = client.get(
        '/api/areas/bistro-foh/notification-outbox',
        headers=headers(manager),
    ).json
    urgent = [item for item in alerts if item['kind'] == 'urgent_exception']
    con = sqlite3.connect(ctx['path'])
    admin_ids = {row[0] for row in con.execute("SELECT id FROM users WHERE role='admin' AND active=1")}
    con.close()
    assert {item['recipient_id'] for item in urgent} == {ctx['users']['manager'], *admin_ids}
    payload = urgent[0]['payload']
    assert payload['record_id'] == saved.json['id']
    assert payload['temperature_c'] == 8
    assert payload['corrective_action'] == 'Move the fictional product and recheck.'

    from server.notification_delivery import render_message
    con = sqlite3.connect(ctx['path'])
    try:
        message = render_message(
            con,
            {'kind': 'urgent_exception', 'area_id': 'bistro-foh', 'recipient_email': 'manager@example.test', 'payload': json.dumps(payload)},
            {'sender': 'synthetic@example.test', 'base_url': 'https://practice.example.test'},
        )
    finally:
        con.close()
    assert message['Subject'].startswith('URGENT')
    assert 'Immediate food-safety exception alert' in message.get_content()


def test_weekly_review_actions_are_resolved_by_append_only_events(ctx):
    client, manager, admin = ctx['client'], ctx['tokens']['manager'], ctx['admin']
    start = prior_week_start()
    create_checklist(client, manager, admin)
    submit_url = '/api/areas/bistro-foh/weekly-reviews'
    first = client.post(
        submit_url,
        headers=headers(manager),
        json=review_payload(
            'week_start', start, acknowledge=True,
            actions=['Review the missed fictional opening checks.'],
        ),
    )
    assert first.status_code == 201
    action_id = first.json['summary']['outstanding_management_actions'][0]['action_id']

    # Outstanding findings cannot be cleared just by resolving the action;
    # the review must still explicitly account for the incomplete checks.
    second = client.post(
        submit_url,
        headers=headers(manager),
        json=review_payload(
            'week_start', start, completed=[action_id],
        ),
    )
    assert second.status_code == 409
    assert client.get(
        f'/api/areas/bistro-foh/weekly-reviews?week_start={start.isoformat()}',
        headers=headers(manager),
    ).json['history'][0]['id'] == first.json['id']
