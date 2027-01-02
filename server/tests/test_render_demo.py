import os
import sqlite3

import pytest


@pytest.mark.parametrize('name', ['Marlon', 'Louisa'])
def test_stray_whitespace_does_not_block_demo_sign_in(tmp_path, monkeypatch, caplog, name):
    passwords = {'Marlon': 'Marlon-Synthetic-Password-2027', 'Louisa': 'Louisa-Synthetic-Password-2027'}
    other = 'Louisa' if name == 'Marlon' else 'Marlon'
    monkeypatch.setenv('RENDER_DEMO_DIR', str(tmp_path / 'render-demo'))
    for person, password in passwords.items():
        monkeypatch.setenv(f'{person.upper()}_DEMO_PASSWORD', f' {password} \r\n')

    from server.render_demo import prepare_demo
    from server.core import create_app

    caplog.clear()
    database = prepare_demo(tmp_path / 'render-demo')
    assert f'{name.upper()}_DEMO_PASSWORD had surrounding spaces' in caplog.text
    assert passwords[name] not in caplog.text

    client = create_app({'TESTING': True, 'DATABASE': str(database), 'DEMO_READ_ONLY': True}).test_client()
    email = name.lower() + '-demo@example.test'
    for typed in (passwords[name], f' {passwords[name]} '):
        response = client.post('/api/login', json={'email': email, 'password': typed})
        assert response.status_code == 200 and response.json['user']['demo_read_only'] is True
    assert client.post('/api/login', json={'email': email, 'password': passwords[other]}).status_code == 401

    # A redeploy that reuses the database must replace the old hash.
    replacement = f'Replacement-{name}-Password-2027'
    monkeypatch.setenv(f'{name.upper()}_DEMO_PASSWORD', replacement)
    prepare_demo(tmp_path / 'render-demo')
    assert client.post('/api/login', json={'email': email, 'password': passwords[name]}).status_code == 401
    assert client.post('/api/login', json={'email': email, 'password': replacement}).status_code == 200


def test_render_demo_is_isolated_and_passwords_are_separate(tmp_path, monkeypatch):
    directory = tmp_path / 'render-demo'
    monkeypatch.setenv('RENDER_DEMO_DIR', str(directory))
    monkeypatch.setenv('MARLON_DEMO_PASSWORD', 'Marlon-Synthetic-Password-2027')
    monkeypatch.setenv('LOUISA_DEMO_PASSWORD', 'Louisa-Synthetic-Password-2027')

    from server.render_demo import prepare_demo
    from server.core import create_app

    database = prepare_demo(directory)
    app = create_app({'TESTING': True, 'DATABASE': str(database), 'DEMO_READ_ONLY': True})
    client = app.test_client()

    page = client.get('/central')
    assert page.status_code == 200
    assert b'<body data-demo-read-only="true">' in page.data
    assert "default-src 'self'" in page.headers['Content-Security-Policy']
    ordinary = create_app({'TESTING': True, 'DATABASE': str(database)}).test_client()
    assert b'data-demo-read-only' not in ordinary.get('/central').data

    assert client.post('/api/login', json={
        'email': 'marlon-demo@example.test',
        'password': 'Louisa-Synthetic-Password-2027',
    }).status_code == 401
    assert client.post('/api/login', json={
        'email': 'louisa-demo@example.test',
        'password': 'Marlon-Synthetic-Password-2027',
    }).status_code == 401
    marlon = client.post('/api/login', json={
        'email': 'marlon-demo@example.test',
        'password': 'Marlon-Synthetic-Password-2027',
    })
    louisa = client.post('/api/login', json={
        'email': 'louisa-demo@example.test',
        'password': 'Louisa-Synthetic-Password-2027',
    })
    assert marlon.status_code == 200 and marlon.json['user']['demo_read_only'] is True
    assert louisa.status_code == 200 and louisa.json['user']['demo_read_only'] is True

    for response in (marlon, louisa):
        headers = {'Authorization': 'Bearer ' + response.json['token']}
        assert client.post('/api/areas/deli/records', headers=headers, json={}).status_code == 403
        assert client.get('/api/users', headers=headers).status_code == 403

    with sqlite3.connect(database) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert conn.execute('SELECT marker FROM fictional_demo_marker').fetchall() == [('fictional-only-v1',)]
