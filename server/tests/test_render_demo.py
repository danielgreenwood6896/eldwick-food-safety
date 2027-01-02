import os
import sqlite3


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
