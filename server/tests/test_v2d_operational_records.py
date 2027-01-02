import json
from datetime import date

from server.tests.test_backend import ctx, headers
from server.schedules import sync_task_occurrences


AREA = 'bistro-boh'
BASE = '/api/areas/' + AREA


def test_delivery_service_waste_probe_and_boh_restrictions(ctx):
    c = ctx['client']
    staff = ctx['admin']

    delivery = c.post(BASE + '/deliveries', headers=headers(staff), json={
        'supplier': 'Fictional supplier',
        'description': 'Fictional chilled product',
        'delivery_condition': 'satisfactory',
        'temperature_required': True,
        'temperature_c': 3,
        'outcome': 'accepted',
        'stock_disposition': 'Placed into stock',
    })
    assert delivery.status_code == 201

    rejected = c.post(BASE + '/deliveries', headers=headers(staff), json={
        'supplier': 'Fictional supplier',
        'description': 'Fictional damaged product',
        'delivery_condition': 'damaged',
        'temperature_required': False,
        'outcome': 'rejected',
        'corrective_action': 'Returned to supplier',
        'stock_disposition': 'Returned',
    })
    assert rejected.status_code == 201

    service = c.post(BASE + '/service-temperatures', headers=headers(staff), json={
        'process': 'Cooking',
        'product': 'Fictional casserole',
        'temperature_c': 76,
        'approved_min_c': 75,
        'approved_max_c': None,
    })
    assert service.status_code == 201 and service.json['passed'] is True

    wrong_area = c.post('/api/areas/bistro-foh/service-temperatures', headers=headers(staff), json={
        'process': 'Cooking', 'product': 'Test', 'temperature_c': 75,
        'approved_min_c': 75, 'approved_max_c': None,
    })
    assert wrong_area.status_code == 403

    waste = c.post(BASE + '/food-waste', headers=headers(staff), json={
        'food': 'Fictional test item',
        'quantity': 2,
        'unit': 'kg',
        'reason': 'Spoiled',
        'disposal_method': 'Food waste bin',
    })
    assert waste.status_code == 201

    probe = c.post(BASE + '/probe-calibrations', headers=headers(staff), json={
        'probe_identity': 'Fictional probe',
        'test_method': 'Ice point',
        'readings': [0.1, -0.1],
        'approved_tolerance': 0.5,
        'recheck_required': False,
    })
    assert probe.status_code == 201 and probe.json['passed'] is True

    records = c.get(BASE + '/operational-records?from=2020-01-01&to=2030-01-01', headers=headers(staff))
    assert records.status_code == 200
    types = {row['record_type'] for row in records.json['records']}
    assert {'delivery', 'service_temperature', 'food_waste', 'probe_calibration'} <= types


def test_period_occurrences_persist_and_regenerate_without_duplicates(ctx):
    c = ctx['client']
    admin = ctx['admin']
    for recurrence in ('weekly', 'monthly', 'quarterly', 'four_weekly'):
        created = c.post(BASE + '/tasks', headers=headers(admin), json={
            'title': 'Fictional ' + recurrence + ' test',
            'recurrence': recurrence,
            'anchor_date': '2026-01-01',
            'category': 'other',
        })
        assert created.status_code in (201, 202)

    import sqlite3
    con = sqlite3.connect(ctx['path'], isolation_level=None)
    con.row_factory = sqlite3.Row
    assert sync_task_occurrences(con, AREA, date(2026, 1, 5)) >= 2
    assert sync_task_occurrences(con, AREA, date(2026, 1, 5)) >= 0
    count = con.execute("SELECT COUNT(*) FROM task_occurrences").fetchone()[0]
    assert sync_task_occurrences(con, AREA, date(2026, 1, 6)) == 0
    assert con.execute("SELECT COUNT(*) FROM task_occurrences").fetchone()[0] == count

    assert sync_task_occurrences(con, AREA, date(2026, 2, 2)) >= 1
    overdue = con.execute("SELECT COUNT(*) FROM task_occurrences WHERE status='overdue'").fetchone()[0]
    assert overdue >= 1
    con.close()

    response = c.get(BASE + '/task-occurrences', headers=headers(admin))
    assert response.status_code == 200
    assert any(row['status'] in ('outstanding', 'overdue', 'completed') for row in response.json)


def test_four_weekly_periods_and_closure_reopening(ctx):
    c = ctx['client']
    admin = ctx['admin']
    task = c.post(BASE + '/tasks', headers=headers(admin), json={
        'title': 'Fictional four-week closure test',
        'recurrence': 'four_weekly',
        'anchor_date': '2026-01-05',
        'category': 'other',
    })
    assert task.status_code in (201, 202)

    import sqlite3
    con = sqlite3.connect(ctx['path'], isolation_level=None)
    con.row_factory = sqlite3.Row
    sync_task_occurrences(con, AREA, date(2026, 1, 5))
    occurrences = con.execute(
        "SELECT period_key,period_start,period_end,status FROM task_occurrences "
        "WHERE task_id=? ORDER BY period_start",
        (task.json['id'],),
    ).fetchall()
    assert len(occurrences) == 1
    assert occurrences[0]['period_key'].startswith('four-week:')
    assert occurrences[0]['period_start'] == '2026-01-05'
    assert occurrences[0]['period_end'] == '2026-02-01'

    weekly = c.post(BASE + '/tasks', headers=headers(admin), json={
        'title': 'Fictional weekly closure test',
        'recurrence': 'weekly',
        'anchor_date': '2026-01-01',
        'category': 'other',
    })
    assert weekly.status_code in (201, 202)
    sync_task_occurrences(con, AREA, date(2026, 1, 5))
    con.close()

    sync = c.post(BASE + '/schedule', headers=headers(admin), json={
        'closed_weekdays': [],
        'holidays': [],
        'closure_periods': [{
            'start_day': '2026-01-10',
            'end_day': '2026-01-12',
            'reason': 'Fictional annual closure',
            'active': True,
        }],
    })
    assert sync.status_code == 204

    con = sqlite3.connect(ctx['path'], isolation_level=None)
    con.row_factory = sqlite3.Row
    sync_task_occurrences(con, AREA, date(2026, 1, 12))
    row = con.execute(
        "SELECT status FROM task_occurrences WHERE task_id=? AND period_key='week:2026-01-05'",
        (weekly.json['id'],),
    ).fetchone()
    if row is not None:
        assert row['status'] == 'outstanding'
    con.close()

    closed_completion = c.post(BASE + '/tasks/' + weekly.json['id'] + '/complete',
                               headers=headers(admin),
                               json={'passed': True, 'scheduled_for': '2026-01-12'})
    assert closed_completion.status_code == 404

    reopen = c.post(BASE + '/schedule', headers=headers(admin), json={
        'closed_weekdays': [],
        'holidays': [],
        'closure_periods': [],
    })
    assert reopen.status_code == 204

    con = sqlite3.connect(ctx['path'], isolation_level=None)
    con.row_factory = sqlite3.Row
    sync_task_occurrences(con, AREA, date(2026, 1, 13))
    row = con.execute(
        "SELECT status FROM task_occurrences WHERE task_id=? AND period_key='week:2026-01-05'",
        (weekly.json['id'],),
    ).fetchone()
    if row is not None:
        assert row['status'] == 'overdue'
    con.close()

    reopened_completion = c.post(BASE + '/tasks/' + weekly.json['id'] + '/complete',
                                 headers=headers(admin),
                                 json={'passed': True, 'scheduled_for': '2026-01-11'})
    assert reopened_completion.status_code == 201, reopened_completion.json
