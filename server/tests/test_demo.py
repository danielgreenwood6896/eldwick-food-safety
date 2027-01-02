import json
import sqlite3
import stat
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from server.core import create_app
from server.demo import create_demo, revoke_demo
from server.tests.test_backend import SITES, ctx, headers


def test_fictional_demo_is_isolated_read_only_and_revocable(tmp_path):
    directory = create_demo(tmp_path/'fictional-demo')
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    for name in ('credentials.json', 'operator.json', 'demo.sqlite3'):
        assert stat.S_IMODE((directory/name).stat().st_mode) & 0o077 == 0
    with (directory/'credentials.json').open() as stream:
        credentials = json.load(stream)
    with (directory/'operator.json').open() as stream:
        operator = json.load(stream)
    setup = create_app({'TESTING': True, 'DATABASE': str(directory/'demo.sqlite3')}).test_client()
    setup_token = setup.post('/api/login', json=operator).json['token']
    task = setup.post('/api/areas/deli/tasks', headers=headers(setup_token),
                      json={'title': 'Fictional weekly task', 'recurrence': 'weekly'})
    assert task.status_code == 201
    app = create_app({'TESTING': True, 'DATABASE': str(directory/'demo.sqlite3'), 'DEMO_READ_ONLY': True})
    client = app.test_client()
    today = datetime.now(ZoneInfo('Europe/London')).date()
    day = today.isoformat()
    monday = today-timedelta(days=today.weekday())
    week_start = (monday-timedelta(days=7)).isoformat()
    four_week_start = (monday-timedelta(days=28)).isoformat()
    for name in ('Marlon', 'Louisa'):
        account = credentials[name]
        login = client.post('/api/login', json={'email': account['email'], 'password': account['password']})
        assert login.status_code == 200
        token = login.json['token']
        for area in SITES:
            for kind in ('opening', 'closing'):
                versions = client.get(f'/api/areas/{area}/checklists/{kind}', headers=headers(token))
                assert versions.status_code == 200 and len(versions.json) == 1
            records = client.get(f'/api/areas/{area}/records?from={day}&to={day}', headers=headers(token))
            assert records.status_code == 200
            assert {'opening', 'closing'} <= {record['activity'] for record in records.json['records']}
            assert client.get(f'/api/areas/{area}/operational-records?from={day}&to={day}', headers=headers(token)).status_code == 200
            assert client.get(f'/api/areas/{area}/incidents', headers=headers(token)).status_code == 200
            assert client.get(f'/api/areas/{area}/weekly-reviews?week_start={week_start}', headers=headers(token)).status_code == 200
            assert client.post(f'/api/areas/{area}/weekly-reviews', headers=headers(token), json={}).status_code == 403
            assert client.post(f'/api/areas/{area}/records', headers=headers(token), json={}).status_code == 403
        assert client.get(f'/api/four-weekly-reviews?period_start={four_week_start}', headers=headers(token)).status_code == 200
        assert client.post('/api/four-weekly-reviews', headers=headers(token), json={}).status_code == 403
        assert client.get('/api/areas/deli/tasks/today', headers=headers(token)).status_code == 200
        assert client.get('/api/areas/creamery/batches', headers=headers(token)).status_code == 200
        assert client.get('/api/areas/creamery/batch-configuration', headers=headers(token)).status_code == 200
        assert client.get('/api/areas/creamery/makesheet-templates', headers=headers(token)).status_code == 200
        assert client.post('/api/areas/creamery/makesheet-templates', headers=headers(token), json={}).status_code == 403
        assert client.post('/api/areas/creamery/batches', headers=headers(token), json={}).status_code == 403
        assert client.get('/api/archives', headers=headers(token)).status_code == 200
        licensing_config = client.get('/api/areas/bistro-foh/licensing/configuration', headers=headers(token))
        assert licensing_config.status_code == 200
        assert 'Fictional demonstration only' in licensing_config.json['premises_licence_conditions']
        licensing_records = client.get('/api/areas/bistro-foh/licensing/records', headers=headers(token))
        assert licensing_records.status_code == 200
        assert {record['record_type'] for record in licensing_records.json} == {'age_verification', 'licensing_incident'}
        assert client.get('/api/areas/deli/licensing/records', headers=headers(token)).status_code == 404
        assert client.post('/api/areas/bistro-foh/licensing/records', headers=headers(token), json={}).status_code == 403
        assert client.post('/api/areas/bistro-foh/licensing/configuration', headers=headers(token), json={}).status_code == 403
        assert client.post('/api/areas/bistro-foh/archives/generate', headers=headers(token), json={}).status_code == 403
        units = client.get('/api/areas/bistro-boh/temperature-slots', headers=headers(token)).json
        assert [(unit['equipment_name'], unit['max_c']) for unit in units] == [
            ('Meat Fridge', 5), ('Veg Fridge', 5), ('Cheese Fridge', 5),
            ('Freezer 1', -18), ('Freezer 2', -18),
        ]
        assert all(unit['confirmed'] for unit in units)
        records = client.get(f'/api/areas/bistro-boh/records?from={day}&to={day}', headers=headers(token)).json['records']
        assert len([record for record in records if record['activity'] == 'temperature']) == 10
        assert client.get('/api/archives/anything/download', headers=headers(token)).status_code == 404
        licensing_archives = [item for item in client.get('/api/archives', headers=headers(token)).json
                      if item['document_type'].startswith('licensing_')]
        assert len(licensing_archives) == 2
        downloaded_licensing = [client.get(f"/api/archives/{item['id']}/download", headers=headers(token))
                    for item in licensing_archives]
        assert all(response.status_code == 200 and response.data.startswith(b'%PDF-1.4')
               for response in downloaded_licensing)
        assert any(b'Fictional demonstration: age could not be verified' in response.data
               for response in downloaded_licensing)
        assert any(b'Fictional demonstration incident' in response.data
               for response in downloaded_licensing)
    revoke_demo(directory, 'Marlon')
    assert client.post('/api/login', json={'email': credentials['Marlon']['email'],
                                           'password': credentials['Marlon']['password']}).status_code == 401
    assert client.post('/api/login', json={'email': credentials['Louisa']['email'],
                                           'password': credentials['Louisa']['password']}).status_code == 200
    with sqlite3.connect(directory/'demo.sqlite3') as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert conn.execute('SELECT COUNT(*) FROM task_occurrences').fetchone()[0] == 0
        conn.execute("UPDATE users SET expires_at='2000-01-01T00:00:00.000Z' WHERE email=?",
                     (credentials['Louisa']['email'],))
    assert client.post('/api/login', json={'email': credentials['Louisa']['email'],
                                           'password': credentials['Louisa']['password']}).status_code == 401
    assert client.get('/api/me', headers=headers(token)).status_code == 401


def test_demo_mode_rejects_non_demo_database(ctx):
    with pytest.raises(RuntimeError, match='separate fictional demo database'):
        create_app({'DATABASE': ctx['path'], 'DEMO_READ_ONLY': True})
