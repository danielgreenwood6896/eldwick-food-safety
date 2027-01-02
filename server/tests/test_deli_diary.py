"""Focused API tests for the Deli daily diary pilot."""
pytest_plugins = ('server.tests.test_backend',)

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from server.tests.test_backend import headers, password
from server.tests.test_job3c import create_equipment, approve_draft
from server.operations import required_daily_readings


def create_deli_checklist(client, manager, admin, kind):
    question = {
        'id': f'synthetic-{kind}', 'text': f'Fictional {kind} check',
        'instructions': 'Synthetic test only', 'active': True, 'mandatory': True,
        'recurrence': 'daily', 'temperature': False, 'note': False,
        'photo': False, 'min': None, 'max': None,
    }
    response = client.post(
        f'/api/areas/deli/checklists/{kind}', headers=headers(manager),
        json={'base_version': 0, 'questions': [question], 'change': 'Synthetic test setup'},
    )
    assert response.status_code == 202
    return approve_draft(client, 'deli', response.json['id'], manager, admin)


def create_deli_staff(client, admin):
    secret = password()
    response = client.post('/api/users', headers=headers(admin), json={
        'email': 'deli-staff@example.test', 'display_name': 'Synthetic Deli staff',
        'role': 'staff', 'areas': ['deli'], 'password': secret,
    })
    assert response.status_code == 201
    login = client.post('/api/login', json={
        'email': 'deli-staff@example.test', 'password': secret,
    })
    assert login.status_code == 200
    return login.json['token']


def record_check(client, token, kind, version, result='Yes', exception=None):
    data = {'answers': {f'synthetic-{kind}': {'answer': result}}}
    if exception is not None:
        data['exception'] = exception
    return client.post('/api/areas/deli/records', headers=headers(token), json={
        'activity': kind, 'checklist_version_id': version['id'], 'data': data,
        'corrective_action': 'Synthetic immediate action' if result == 'No' else '',
    })


def create_daily_controls(client, ctx, frequency='twice daily'):
    equipment = create_equipment(client, 'deli', ctx['tokens']['manager'], ctx['admin'], {
        'name': 'Synthetic Deli fridge', 'category': 'Fridge', 'min_c': 0,
        'max_c': 5, 'monitoring_frequency': frequency,
    })
    assert equipment.status_code == 201
    opening = create_deli_checklist(client, ctx['tokens']['manager'], ctx['admin'], 'opening')
    closing = create_deli_checklist(client, ctx['tokens']['manager'], ctx['admin'], 'closing')
    return equipment.json['id'], opening, closing


def test_latest_equipment_temperature_is_valid_and_scoped_to_that_equipment(ctx):
    client, admin = ctx['client'], ctx['admin']
    manager = ctx['tokens']['manager']
    staff = create_deli_staff(client, admin)
    fridge = create_equipment(client, 'deli', manager, admin, {
        'name': 'Synthetic latest-reading fridge', 'category': 'Fridge',
        'min_c': 0, 'max_c': 5, 'monitoring_frequency': 'twice daily',
    }).json['id']
    freezer = create_equipment(client, 'deli', manager, admin, {
        'name': 'Synthetic latest-reading freezer', 'category': 'Freezer',
        'min_c': -25, 'max_c': -15, 'monitoring_frequency': 'twice daily',
    }).json['id']
    empty = create_equipment(client, 'deli', manager, admin, {
        'name': 'Synthetic unmeasured equipment', 'category': 'Fridge',
        'min_c': 0, 'max_c': 5, 'monitoring_frequency': 'twice daily',
    }).json['id']

    def save(equipment, temperature):
        response = client.post('/api/areas/deli/records', headers=headers(staff), json={
            'activity': 'temperature',
            'data': {'equipment_id': equipment, 'temperature_c': temperature},
        })
        assert response.status_code == 201

    save(fridge, 4.1)
    save(freezer, -19.0)
    save(freezer, -18.6)
    with sqlite3.connect(ctx['path']) as conn:
        user_id = conn.execute(
            "SELECT id FROM users WHERE email='deli-staff@example.test'",
        ).fetchone()[0]
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        conn.execute(
            'INSERT INTO records(id,area_id,activity,user_id,display_name,submitted_at,passed,equipment_id,data) VALUES(?,?,?,?,?,?,?,?,?)',
            ('synthetic-invalid-temperature', 'deli', 'temperature', user_id, 'Synthetic Deli staff', future, 1, freezer, json.dumps({'temperature_c': 'invalid'})),
        )

    def latest(area, equipment):
        return client.get(
            f'/api/areas/{area}/equipment/{equipment}/latest-temperature',
            headers=headers(staff),
        )

    assert latest('deli', freezer).json == {'temperature_c': -18.6}
    assert latest('deli', fridge).json == {'temperature_c': 4.1}
    assert latest('deli', empty).json == {'temperature_c': None}
    assert latest('bistro-boh', freezer).status_code == 403


def test_deli_satisfactory_day_signoff_and_area_isolation(ctx):
    client, manager, admin = ctx['client'], ctx['tokens']['manager'], ctx['admin']
    staff = create_deli_staff(client, admin)
    equipment, opening, closing = create_daily_controls(client, ctx)

    assert record_check(client, staff, 'opening', opening).status_code == 201
    for temperature in (3.4, 4.1):
        response = client.post('/api/areas/deli/records', headers=headers(staff), json={
            'activity': 'temperature',
            'data': {'equipment_id': equipment, 'temperature_c': temperature},
        })
        assert response.status_code == 201 and response.json['passed'] is True
    assert record_check(client, staff, 'closing', closing).status_code == 201

    assert client.post('/api/areas/deli/diary-signoffs', headers=headers(staff), json={
        'outcome': 'satisfactory', 'outstanding_issues': '',
    }).status_code == 403
    signoff = client.post('/api/areas/deli/diary-signoffs', headers=headers(manager), json={
        'outcome': 'satisfactory', 'outstanding_issues': '',
    })
    assert signoff.status_code == 201 and signoff.json['passed'] is True
    assert client.post('/api/areas/deli/diary-signoffs', headers=headers(manager), json={
        'outcome': 'satisfactory', 'outstanding_issues': '',
    }).status_code == 409

    today = datetime.now(ZoneInfo('Europe/London')).date().isoformat()
    page = client.get('/api/areas/deli/records', headers=headers(staff), query_string={
        'from': today, 'to': today,
    })
    assert page.status_code == 200
    activities = [record['activity'] for record in page.json['records']]
    assert activities.count('opening') == activities.count('closing') == 1
    assert activities.count('temperature') == 2
    assert activities.count('diary_signoff') == 1
    assert client.get('/api/areas/bistro-foh/records', headers=headers(staff), query_string={
        'from': today, 'to': today,
    }).status_code == 403
    assert client.get('/api/areas/deli/records', headers=headers(ctx['tokens']['staff']), query_string={
        'from': today, 'to': today,
    }).status_code == 403
    archive=client.post('/api/areas/deli/archives/generate',headers=headers(manager),json={
        'document_type':'daily_diary','period_start':today,'period_end':today,
    })
    assert archive.status_code==201
    download=client.get('/api/archives/'+archive.json['id']+'/download',headers=headers(manager))
    assert download.status_code==200
    assert b'Synthetic Deli fridge' in download.data
    assert b'temperature 3.4 C' in download.data or b'temperature 4.1 C' in download.data


def test_daily_checks_do_not_require_the_optional_manager_note(ctx):
    client, admin = ctx['client'], ctx['admin']
    staff = create_deli_staff(client, admin)
    equipment, opening, closing = create_daily_controls(client, ctx)

    assert record_check(client, staff, 'opening', opening).status_code == 201
    for temperature in (3.4, 4.1):
        response = client.post('/api/areas/deli/records', headers=headers(staff), json={
            'activity': 'temperature',
            'data': {'equipment_id': equipment, 'temperature_c': temperature},
        })
        assert response.status_code == 201 and response.json['passed'] is True
    assert record_check(client, staff, 'closing', closing).status_code == 201

    today = datetime.now(ZoneInfo('Europe/London')).date().isoformat()
    page = client.get('/api/areas/deli/records', headers=headers(staff), query_string={
        'from': today, 'to': today,
    })
    assert page.status_code == 200
    activities = [record['activity'] for record in page.json['records']]
    assert activities.count('opening') == activities.count('closing') == 1
    assert activities.count('temperature') == 2
    assert 'diary_signoff' not in activities


def test_deli_exception_requires_details_and_blocks_satisfactory_signoff(ctx):
    client, manager, admin = ctx['client'], ctx['tokens']['manager'], ctx['admin']
    staff = create_deli_staff(client, admin)
    equipment, opening, closing = create_daily_controls(client, ctx, 'daily')
    assert record_check(client, staff, 'opening', opening).status_code == 201
    assert record_check(client, staff, 'closing', closing).status_code == 201

    invalid = client.post('/api/areas/deli/records', headers=headers(staff), json={
        'activity': 'temperature',
        'data': {'equipment_id': equipment, 'temperature_c': 8},
        'corrective_action': 'Synthetic immediate action',
    })
    assert invalid.status_code == 400
    exception = {
        'problem': 'Fictional reading above approved limit',
        'affected': 'Synthetic fridge and contents',
        'follow_up': 'Manager to verify disposal and recheck',
        'follow_up_status': 'outstanding',
    }
    saved = client.post('/api/areas/deli/records', headers=headers(staff), json={
        'activity': 'temperature',
        'data': {'equipment_id': equipment, 'temperature_c': 8, 'exception': exception},
        'corrective_action': 'Fictional corrective action',
    })
    assert saved.status_code == 201 and saved.json['passed'] is False
    blocked = client.post('/api/areas/deli/diary-signoffs', headers=headers(manager), json={
        'outcome': 'satisfactory', 'outstanding_issues': '',
    })
    assert blocked.status_code == 409
    assert any('exception remains unresolved' in item for item in blocked.json['blockers'])
    reviewed = client.post('/api/areas/deli/diary-signoffs', headers=headers(manager), json={
        'outcome': 'outstanding', 'outstanding_issues': 'Synthetic manager follow-up required',
    })
    assert reviewed.status_code == 201 and reviewed.json['passed'] is False
    assert required_daily_readings('2 times per day') == 2


def test_unresolved_opening_exception_cannot_be_hidden_by_later_pass(ctx):
    client, manager, admin = ctx['client'], ctx['tokens']['manager'], ctx['admin']
    staff = create_deli_staff(client, admin)
    equipment, opening, closing = create_daily_controls(client, ctx, 'daily')
    exception = {
        'problem': 'Fictional opening check failure',
        'affected': 'Synthetic Deli fridge',
        'follow_up': 'Manager to verify the fictional fridge',
        'follow_up_status': 'outstanding',
    }

    assert record_check(client, staff, 'opening', opening, 'No', exception).status_code == 201
    assert record_check(client, staff, 'opening', opening).status_code == 201
    assert client.post('/api/areas/deli/records', headers=headers(staff), json={
        'activity': 'temperature',
        'data': {'equipment_id': equipment, 'temperature_c': 4},
    }).status_code == 201
    assert record_check(client, staff, 'closing', closing).status_code == 201

    signoff = client.post('/api/areas/deli/diary-signoffs', headers=headers(manager), json={
        'outcome': 'satisfactory', 'outstanding_issues': '',
    })
    assert signoff.status_code == 409
    assert any('Opening checks have an unresolved failed result' in item for item in signoff.json['blockers'])


def test_daily_frequency_parser_refuses_ambiguous_values():
    assert required_daily_readings('daily') == 1
    assert required_daily_readings('twice a day') == 2
    assert required_daily_readings('3 times per day') == 3
    assert required_daily_readings('weekly') is None
    assert required_daily_readings('as needed') is None
    assert required_daily_readings('') is None


def test_deli_scheduled_task_failure_keeps_exception_details(ctx):
    client, manager, admin = ctx['client'], ctx['tokens']['manager'], ctx['admin']
    staff = create_deli_staff(client, admin)
    task = client.post('/api/areas/deli/tasks', headers=headers(manager), json={
        'title': 'Synthetic Deli check', 'category': 'other',
        'recurrence': 'daily', 'deadline': '12:00', 'mandatory': True,
    })
    assert task.status_code == 201
    url = f"/api/areas/deli/tasks/{task.json['id']}/complete"
    assert client.post(url, headers=headers(staff), json={
        'passed': False, 'corrective_action': 'Synthetic immediate action',
    }).status_code == 400
    exception = {
        'problem': 'Fictional task failure',
        'affected': 'Synthetic Deli equipment',
        'follow_up': 'Manager to recheck',
        'follow_up_status': 'completed',
    }
    saved = client.post(url, headers=headers(staff), json={
        'passed': False, 'corrective_action': 'Synthetic immediate action',
        'exception': exception,
    })
    assert saved.status_code == 201 and saved.json['passed'] is False
    today = datetime.now(ZoneInfo('Europe/London')).date().isoformat()
    records = client.get('/api/areas/deli/records', headers=headers(staff), query_string={
        'from': today, 'to': today,
    }).json['records']
    task_record = next(record for record in records if record['activity'] == 'task')
    assert task_record['data']['exception'] == exception
