import json
from datetime import datetime
from zoneinfo import ZoneInfo

pytest_plugins = ('server.tests.test_backend',)

from server.tests.test_backend import headers


def policy_payload(**overrides):
    value = {
        'premises_licence_conditions': '',
        'challenge25_policy': 'Synthetic approved policy for testing only.',
        'accepted_id_methods': ['UK photocard driving licence'],
        'incident_categories': [
            'Antisocial or disruptive behaviour', 'Intoxication or refusal of service',
            'Aggressive behaviour', 'Suspected underage purchase',
            'Police or emergency-service involvement', 'Other licensing incident',
        ],
        'escalation_rules': '', 'training_requirements': '',
        'training_review_days': 365, 'retention_days': 2190, 'digital_id_policy': '',
    }
    value.update(overrides)
    return value


def age_payload(**overrides):
    value = {
        'record_type': 'age_verification', 'challenge_outcome': 'failed', 'id_checked': False,
        'verification_method': None, 'sale_outcome': 'refused',
        'refusal_reason': 'Age could not be verified.', 'notes': 'Synthetic test record.',
    }
    value.update(overrides)
    return value


def test_licensing_challenge_invariant_policy_scope_and_private_pdf(ctx, tmp_path, monkeypatch):
    client = ctx['client']
    manager = ctx['tokens']['manager']
    staff = ctx['tokens']['staff']
    inspector = ctx['tokens']['eho']
    url = '/api/areas/bistro-foh/licensing'
    monkeypatch.setenv('FOOD_HUB_ARCHIVE_DIR', str(tmp_path/'inspection-folder'))

    assert client.get(url+'/configuration', headers=headers(staff)).status_code == 200
    assert client.get(url+'/configuration', headers=headers(staff)).json['accepted_id_methods'] == []
    assert client.post(url+'/configuration', headers=headers(staff), json=policy_payload()).status_code == 403
    configured = client.post(url+'/configuration', headers=headers(manager), json=policy_payload())
    assert configured.status_code == 201 and configured.json['version'] == 1
    assert client.post(url+'/configuration', headers=headers(manager), json=policy_payload(
        accepted_id_methods=['UK photocard driving licence', 'Phone screen digital ID'], digital_id_policy='',
    )).status_code == 201

    blocked = client.post(url+'/records', headers=headers(staff), json=age_payload(
        challenge_outcome='failed', id_checked=True,
        verification_method='Phone screen digital ID', sale_outcome='completed', refusal_reason='',
    ))
    assert blocked.status_code == 400
    blocked_digital = client.post(url+'/records', headers=headers(staff), json=age_payload(
        challenge_outcome='passed', id_checked=True,
        verification_method='Phone screen digital ID', sale_outcome='completed', refusal_reason='',
    ))
    assert blocked_digital.status_code == 400

    refusal = client.post(url+'/records', headers=headers(staff), json=age_payload())
    assert refusal.status_code == 201
    accepted = client.post(url+'/records', headers=headers(staff), json=age_payload(
        challenge_outcome='passed', id_checked=True,
        verification_method='UK photocard driving licence', sale_outcome='completed', refusal_reason='',
    ))
    assert accepted.status_code == 201
    unverified = client.post(url+'/records', headers=headers(staff), json=age_payload(
        challenge_outcome='unable_to_verify', id_checked=False, sale_outcome='refused',
        refusal_reason='No suitable evidence was available.',
    ))
    assert unverified.status_code == 201
    incident = client.post(url+'/records', headers=headers(staff), json={
        'record_type': 'licensing_incident', 'category': 'Antisocial or disruptive behaviour',
        'description': 'Synthetic incident.', 'action_taken': 'Synthetic response.',
        'management_notified': True, 'follow_up': 'Manager to review.',
        'follow_up_status': 'outstanding', 'notes': '',
    })
    assert incident.status_code == 201
    assert client.post('/api/areas/deli/licensing/records', headers=headers(staff), json={}).status_code == 404
    assert client.post(url+'/records', headers=headers(inspector), json=age_payload()).status_code == 403
    assert client.post(f"{url}/records/{refusal.json['id']}/events", headers=headers(staff), json={
        'event_type': 'correction', 'status': '', 'note': 'Not authorised',
    }).status_code == 403

    saved_event = client.post(f"{url}/records/{incident.json['id']}/events", headers=headers(manager), json={
        'event_type': 'follow_up', 'status': 'completed', 'note': 'Synthetic manager follow-up completed.',
    })
    assert saved_event.status_code == 201
    records = client.get(url+'/records?q=synthetic', headers=headers(staff))
    assert records.status_code == 200 and len(records.json) == 4
    incident_record = next(item for item in records.json if item['id'] == incident.json['id'])
    assert incident_record['payload']['follow_up_status'] == 'completed'
    assert incident_record['events'][0]['actor_name'] == 'Synthetic manager'
    today = datetime.now(ZoneInfo('Europe/London')).date().isoformat()
    pdf = client.post('/api/areas/bistro-foh/archives/generate', headers=headers(manager), json={
        'document_type': 'licensing_age_register', 'period_start': today, 'period_end': today,
    })
    assert pdf.status_code == 201
    metadata = client.get(f"/api/archives/{pdf.json['id']}", headers=headers(manager))
    assert metadata.status_code == 200 and metadata.json['sha256'] == pdf.json['sha256']
    downloaded = client.get(f"/api/archives/{pdf.json['id']}/download", headers=headers(manager))
    assert downloaded.status_code == 200 and downloaded.data.startswith(b'%PDF-1.4')
    assert b'Challenge 25 failed' in downloaded.data
    assert b'Age could not be verified' in downloaded.data
    assert client.post('/api/areas/deli/archives/generate', headers=headers(manager), json={
        'document_type': 'licensing_age_register', 'period_start': today, 'period_end': today,
    }).status_code == 404
    assert client.post('/api/areas/bistro-foh/archives/generate', headers=headers(manager), json={
        'document_type': 'licensing_age_register', 'period_start': '2027-02-31', 'period_end': '2027-02-31',
    }).status_code == 400
