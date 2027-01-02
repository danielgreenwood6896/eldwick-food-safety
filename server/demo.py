"""Create and run an isolated, fictional, loopback-only read-only demonstration."""
import argparse
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .core import AREAS, bootstrap, create_app

REPOSITORY = Path(__file__).resolve().parent.parent
BOH_CHECKS = {
    'opening': [
        'Equipment on and functioning; report faults.',
        'Record opening fridge/freezer temperatures and check for faults or damage.',
        'Correctly dosed cleaning chemicals and cloths available.',
        'Hand soap and disposable blue rolls stocked.',
        'Antibacterial treatment of food preparation surfaces before use.',
        'Fridge contents in date.',
        'Dry store checked.',
    ],
    'closing': [
        'Equipment switched off as appropriate, left clean and safe.',
        'Fridge/freezer temperatures recorded; doors closed, contents stored safely, labelled and in date.',
        'Surfaces, sinks and equipment cleaned using the approved five-stage method.',
        'Dishwasher emptied, wiped and left with door open.',
        'Dry store swept and mopped.',
        'Kitchen floor swept and mopped.',
    ],
}
UNITS = (
    ('fridge-1', 'Meat Fridge', 'Fridge', 5, 3.4),
    ('fridge-2', 'Veg Fridge', 'Fridge', 5, 2.8),
    ('fridge-3', 'Cheese Fridge', 'Fridge', 5, 4.1),
    ('freezer-1', 'Freezer 1', 'Freezer', -18, -18.6),
    ('freezer-2', 'Freezer 2', 'Freezer', -18, -19.2),
)


def _private_json(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(value, stream)


def _request(client, method, path, *, token=None, data=None, expected=200):
    headers = {'Authorization': 'Bearer '+token} if token else {}
    response = client.open(path, method=method, headers=headers, json=data)
    if response.status_code != expected:
        raise RuntimeError(f'Fictional demo setup failed: {method} {path}: {response.status_code} {response.get_json()}')
    return response.get_json() if response.is_json else None


def _approve(client, area, proposal, proposer, reviewer):
    path = f'/api/areas/{area}/checklist-proposals/{proposal}'
    _request(client, 'POST', path+'/submit', token=proposer, data={})
    return _request(client, 'POST', path+'/decision', token=reviewer,
                    data={'decision': 'approved', 'note': 'Fictional demo review'}, expected=201)


def create_demo(directory):
    """Create new fictional data only; never open or copy an existing database."""
    directory = Path(directory).resolve()
    if directory == REPOSITORY or directory.is_relative_to(REPOSITORY):
        raise ValueError('Demo directory must be outside the repository')
    directory.mkdir(mode=0o700)
    old_umask = os.umask(0o077)
    try:
        path = directory/'demo.sqlite3'
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        app = create_app({'DATABASE': str(path)})
        operator_password = secrets.token_urlsafe(24)
        reviewer_password = secrets.token_urlsafe(24)
        with sqlite3.connect(path, isolation_level=None) as conn:
            bootstrap(conn, 'operator@example.test', 'Synthetic demo operator', operator_password)
        client = app.test_client()
        operator = _request(client, 'POST', '/api/login',
                            data={'email': 'operator@example.test', 'password': operator_password})['token']
        _request(client, 'POST', '/api/users', token=operator, expected=201, data={
            'email': 'reviewer@example.test', 'display_name': 'Synthetic demo reviewer',
            'password': reviewer_password, 'role': 'admin', 'areas': [],
        })
        reviewer = _request(client, 'POST', '/api/login',
                            data={'email': 'reviewer@example.test', 'password': reviewer_password})['token']
        expiry = (datetime.now(timezone.utc)+timedelta(hours=24)).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        credentials = {}
        for name in ('Marlon', 'Louisa'):
            email = name.lower()+'-demo@example.test'
            password = secrets.token_urlsafe(24)
            _request(client, 'POST', '/api/users', token=operator, expected=201, data={
                'email': email, 'display_name': name+' (demo)', 'role': 'eho',
                'password': password, 'areas': [area for area, _ in AREAS], 'expires_at': expiry,
            })
            credentials[name] = {'email': email, 'password': password, 'expires_at': expiry}

        equipment = {}
        for slot, name, category, maximum, reading in UNITS:
            result = _request(client, 'POST', '/api/areas/bistro-boh/equipment', token=operator, expected=201, data={
                'name': name, 'category': category, 'max_c': maximum,
                'monitoring_frequency': 'twice daily', 'change_reason': 'Fictional FSA-reference practice target',
            })
            _approve(client, 'bistro-boh', result['proposal_id'], operator, reviewer)
            _request(client, 'POST', f'/api/areas/bistro-boh/temperature-slots/{slot}',
                     token=operator, expected=204, data={
                         'label': name, 'equipment_id': result['id'], 'confirmed': True,
                         'reason': 'Fictional demonstration mapping',
                     })
            equipment[name] = (result['id'], reading)

        for area, _ in AREAS:
            for kind in ('opening', 'closing'):
                texts = BOH_CHECKS[kind] if area == 'bistro-boh' else ['Fictional demonstration check']
                questions = [{
                    'id': f'{area}-{kind}-{index}', 'text': text, 'instructions': 'Fictional demonstration only',
                    'recurrence': 'daily', 'active': True, 'mandatory': True, 'temperature': False,
                    'temperature_period': kind if area == 'bistro-boh' and index == 1 else None,
                    'note': False, 'photo': False, 'min': None, 'max': None,
                } for index, text in enumerate(texts)]
                proposal = _request(client, 'POST', f'/api/areas/{area}/checklists/{kind}',
                                    token=operator, expected=202, data={
                                        'base_version': 0, 'questions': questions,
                                        'change': 'Fictional demonstration checklist',
                                    })
                version = _approve(client, area, proposal['id'], operator, reviewer)
                data = {'answers': {question['id']: {'answer': 'Yes'} for question in questions}}
                if area == 'bistro-boh':
                    data['temperatures'] = [
                        {'equipment_id': ident, 'temperature_c': reading, 'reading_confirmed': True}
                        for ident, reading in equipment.values()
                    ]
                _request(client, 'POST', f'/api/areas/{area}/records', token=operator, expected=201, data={
                    'activity': kind, 'checklist_version_id': version['id'], 'data': data,
                    'submission_id': f'fictional-{area}-{kind}',
                })
        _request(client, 'POST', '/api/areas/bistro-foh/licensing/configuration', token=operator, expected=201, data={
            'premises_licence_conditions': 'Fictional demonstration only. No actual premises licence conditions are represented.',
            'challenge25_policy': 'Fictional sample policy for demonstration records only.',
            'accepted_id_methods': ['Fictional sample photo identification'],
            'incident_categories': [
                'Antisocial or disruptive behaviour', 'Intoxication or refusal of service',
                'Aggressive behaviour', 'Suspected underage purchase',
                'Police or emergency-service involvement', 'Other licensing incident',
            ],
            'escalation_rules': 'Fictional demonstration guidance only.',
            'training_requirements': 'Fictional demonstration requirement only.',
            'training_review_days': 365, 'retention_days': 30,
            'digital_id_policy': '',
        })
        _request(client, 'POST', '/api/areas/bistro-foh/licensing/records', token=operator, expected=201, data={
            'record_type': 'age_verification', 'challenge_outcome': 'failed', 'id_checked': True,
            'verification_method': 'Fictional sample photo identification', 'sale_outcome': 'refused',
            'refusal_reason': 'Fictional demonstration: age could not be verified.', 'notes': 'Synthetic entry only.',
        })
        _request(client, 'POST', '/api/areas/bistro-foh/licensing/records', token=operator, expected=201, data={
            'record_type': 'licensing_incident', 'category': 'Antisocial or disruptive behaviour',
            'description': 'Fictional demonstration incident.', 'action_taken': 'Fictional staff response.',
            'management_notified': True, 'follow_up': 'Fictional manager review.',
            'follow_up_status': 'outstanding', 'notes': 'Synthetic entry only.',
        })
        today = datetime.now(timezone.utc).astimezone(ZoneInfo('Europe/London')).date().isoformat()
        for document_type in ('licensing_age_register', 'licensing_incident_register'):
            _request(client, 'POST', '/api/areas/bistro-foh/archives/generate', token=operator, expected=201, data={
                'document_type': document_type, 'period_start': today, 'period_end': today,
            })
        with sqlite3.connect(path) as conn:
            if conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('Fictional demo database failed its integrity check')
            conn.execute('CREATE TABLE fictional_demo_marker(marker TEXT NOT NULL)')
            conn.execute("INSERT INTO fictional_demo_marker(marker) VALUES('fictional-only-v1')")
        _private_json(directory/'credentials.json', credentials)
        _private_json(directory/'operator.json', {'email': 'operator@example.test', 'password': operator_password})
    finally:
        os.umask(old_umask)
    return directory


def revoke_demo(directory, name):
    directory = Path(directory).resolve()
    app = create_app({'DATABASE': str(directory/'demo.sqlite3'), 'DEMO_READ_ONLY': True})
    app.config['DEMO_READ_ONLY'] = False
    with (directory/'operator.json').open(encoding='utf-8') as stream:
        operator = json.load(stream)
    client = app.test_client()
    token = _request(client, 'POST', '/api/login', data=operator)['token']
    users = _request(client, 'GET', '/api/users', token=token)
    email = name.lower()+'-demo@example.test'
    user = next((item for item in users if item['email'] == email), None)
    if not user:
        raise ValueError('Demo identity not found')
    _request(client, 'POST', f"/api/users/{user['id']}/deactivate", token=token, expected=204)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('create', 'serve', 'revoke'))
    parser.add_argument('directory')
    parser.add_argument('--name', choices=('Marlon', 'Louisa'))
    parser.add_argument('--port', type=int, default=18766)
    args = parser.parse_args()
    if args.action == 'create':
        path = create_demo(args.directory)
        print(f'Fictional demo created in {path}; credentials are in its owner-only credentials.json.')
    elif args.action == 'revoke':
        if not args.name:
            parser.error('revoke requires --name')
        revoke_demo(args.directory, args.name)
        print(f'{args.name} demo access revoked.')
    else:
        path = Path(args.directory).resolve()/'demo.sqlite3'
        app = create_app({'DATABASE': str(path), 'DEMO_READ_ONLY': True})
        app.run(host='127.0.0.1', port=args.port, debug=False, threaded=True, use_reloader=False)


if __name__ == '__main__':
    main()
