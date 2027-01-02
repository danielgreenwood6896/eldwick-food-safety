import json
import sqlite3
from datetime import datetime, timezone

from server.tests.test_backend import approve_draft, create_checklist, create_equipment, ctx, headers, question


def test_checklist_requires_each_mandatory_answer(ctx):
    client = ctx['client']
    version = create_checklist(client, ctx['admin'], ctx['second_admin'])
    base = '/api/areas/bistro-foh/records'
    payload = {
        'activity': 'opening',
        'checklist_version_id': version['id'],
        'data': {'answers': {'q1': {'answer': 'Yes', 'temperature_c': 3, 'note': 'Fictional reading'}}},
    }

    incomplete = {**payload, 'data': {'answers': {}}}
    assert client.post(base, headers=headers(ctx['tokens']['staff']), json=incomplete).status_code == 400
    saved = client.post(base, headers=headers(ctx['tokens']['staff']), json=payload)
    assert saved.status_code == 201


def test_checklist_problem_is_attributed_to_its_question(ctx):
    client = ctx['client']
    version = create_checklist(client, ctx['admin'], ctx['second_admin'])
    exception = {
        'problem': 'Synthetic check failed',
        'affected': 'Synthetic practice surface',
        'follow_up': 'Synthetic manager follow-up',
        'follow_up_status': 'outstanding',
    }
    response = client.post(
        '/api/areas/bistro-foh/records',
        headers=headers(ctx['tokens']['staff']),
        json={
            'activity': 'opening',
            'checklist_version_id': version['id'],
            'corrective_action': 'See the corrective action recorded against each failed check.',
            'data': {
                'answers': {
                    'q1': {
                        'answer': 'No',
                        'temperature_c': 3,
                        'note': 'Fictional reading',
                        'exception': exception,
                        'corrective_action': 'Synthetic immediate action',
                    },
                },
                'exception': exception,
            },
        },
    )
    assert response.status_code == 201
    rows = client.get(
        '/api/areas/bistro-foh/records',
        headers=headers(ctx['tokens']['staff']),
        query_string={'from': '2027-01-01', 'to': '2027-01-03'},
    ).json['records']
    record = next(row for row in rows if row['id'] == response.json['id'])
    assert record['data']['answers']['q1']['exception'] == exception
    assert record['data']['answers']['q1']['corrective_action'] == 'Synthetic immediate action'


def test_bistro_boh_versions_go_through_independent_approval(ctx):
    client = ctx['client']
    owner = ctx['admin']
    reviewer = ctx['second_admin']
    opening = [
        'Equipment on and functioning; report faults.',
        'Record opening fridge/freezer temperatures and check for faults or damage.',
        'Correctly dosed cleaning chemicals and cloths available.',
        'Hand soap and disposable blue rolls stocked.',
        'Antibacterial treatment of food preparation surfaces before use.',
        'Fridge contents in date.',
        'Dry store checked.',
    ]
    closing = [
        'Equipment switched off as appropriate, left clean and safe.',
        'Fridge/freezer temperatures recorded; doors closed, contents stored safely, labelled and in date.',
        'Surfaces, sinks and equipment cleaned using the approved five-stage method.',
        'Dishwasher emptied, wiped and left with door open.',
        'Dry store swept and mopped.',
        'Kitchen floor swept and mopped.',
    ]
    for kind, texts in (('opening', opening), ('closing', closing)):
        base = f'/api/areas/bistro-boh/checklists/{kind}'
        initial = client.post(
            base,
            headers=headers(owner),
            json={'base_version': 0, 'questions': [question('Synthetic previous version')], 'change': 'Initial synthetic checklist'},
        )
        assert initial.status_code == 202
        previous = approve_draft(client, 'bistro-boh', initial.json['id'], owner, reviewer)
        questions = [{
            'id': f'boh-{kind}-{index + 1}',
            'text': text,
            'instructions': '',
            'recurrence': 'daily',
            'active': True,
            'mandatory': True,
            'temperature': False,
            'note': False,
            'photo': False,
            'min': None,
            'max': None,
        } for index, text in enumerate(texts)]
        questions[1]['temperature_period'] = kind
        draft = client.post(
            base,
            headers=headers(owner),
            json={'base_version': 1, 'questions': questions, 'change': f'Fictional V2-E {kind} checklist proposal'},
        )
        assert draft.status_code == 202
        approved = approve_draft(client, 'bistro-boh', draft.json['id'], owner, reviewer)
        assert approved['decision'] == 'approved'
        versions = client.get(base, headers=headers(owner)).json
        assert [version['version'] for version in versions] == [2, 1]
        assert len(versions[0]['questions']) == len(texts)
        assert versions[1]['id'] == previous['id']
        blocked = client.post(
            '/api/areas/bistro-boh/records',
            headers=headers(owner),
            json={
                'activity': kind,
                'checklist_version_id': versions[0]['id'],
                'data': {'answers': {question['id']: {'answer': 'Yes'} for question in questions}},
            },
        )
        assert blocked.status_code == 409


def test_bistro_boh_temperature_row_requires_confirmation_limits_and_rejects_duplicate(ctx):
    client = ctx['client']
    equipment = create_equipment(
        client,
        'bistro-boh',
        ctx['admin'],
        ctx['second_admin'],
        {
            'name': 'Fictional BOH fridge',
            'category': 'Fridge',
            'min_c': 0,
            'max_c': 5,
            'monitoring_frequency': 'twice daily',
        },
    ).json
    slots_url = '/api/areas/bistro-boh/temperature-slots'
    slots = client.get(slots_url, headers=headers(ctx['admin'])).json
    assert len(slots) == 5
    assert sum(slot['slot_type'] == 'fridge' for slot in slots) == 4
    assert sum(slot['slot_type'] == 'freezer' for slot in slots) == 1

    slot = next(item for item in slots if item['slot_id'] == 'fridge-1')
    mapping = {
        'label': 'Fictional fridge row 1',
        'equipment_id': equipment['id'],
        'confirmed': True,
        'reason': 'Fictional test mapping',
    }
    assert client.post(f'{slots_url}/fridge-1', headers=headers(ctx['admin']), json=mapping).status_code == 204
    assert client.post(f'{slots_url}/fridge-2', headers=headers(ctx['admin']), json=mapping).status_code == 409

    record_url = '/api/areas/bistro-boh/records'
    payload = {
        'activity': 'temperature',
        'corrective_action': 'Synthetic corrective action',
        'data': {
            'equipment_id': equipment['id'],
            'temperature_c': 8.0,
            'reading_period': 'opening',
            'reading_confirmed': True,
            'temperature_slot_id': slot['slot_id'],
            'exception': {
                'problem': 'Fictional reading outside approved limit',
                'affected': 'Fictional practice stock',
                'follow_up': 'Fictional follow-up',
                'follow_up_status': 'completed',
            },
        },
    }
    saved = client.post(record_url, headers=headers(ctx['admin']), json=payload)
    assert saved.status_code == 201
    assert saved.json['passed'] is False
    assert client.post(record_url, headers=headers(ctx['admin']), json=payload).status_code == 409
    unconfirmed = {**payload, 'data': {**payload['data'], 'reading_period': 'closing', 'reading_confirmed': False}}
    assert client.post(record_url, headers=headers(ctx['admin']), json=unconfirmed).status_code == 400
    with sqlite3.connect(ctx['path']) as conn:
        row = conn.execute(
            'SELECT reading_day,reading_period,temperature_slot_id,data FROM records WHERE id=?',
            (saved.json['id'],),
        ).fetchone()
    assert row[0] is not None and row[1:3] == ('opening', slot['slot_id'])
    assert json.loads(row[3])['temperature_c'] == 8.0


def test_creamery_batch_versions_configuration_links_and_roles(ctx):
    client = ctx['client']
    admin = ctx['admin']
    staff_password = 'synthetic-creamery-staff-password'
    staff = client.post(
        '/api/users',
        headers=headers(admin),
        json={
            'email': 'creamery-staff@example.test',
            'display_name': 'Synthetic Creamery staff',
            'role': 'staff',
            'password': staff_password,
            'areas': ['creamery'],
        },
    )
    assert staff.status_code == 201
    staff_token = client.post(
        '/api/login',
        json={'email': 'creamery-staff@example.test', 'password': staff_password},
    ).json['token']
    assert client.post(
        '/api/areas/creamery/batch-configuration',
        headers=headers(staff_token),
        json={'base_version': 0, 'fields': [], 'stages': [], 'change_note': 'Not authorised'},
    ).status_code == 403
    eho_password = 'synthetic-creamery-eho-password'
    eho = client.post(
        '/api/users',
        headers=headers(admin),
        json={
            'email': 'creamery-eho@example.test',
            'display_name': 'Synthetic Creamery inspector',
            'role': 'eho',
            'password': eho_password,
            'areas': ['creamery'],
            'expires_at': '2027-01-03T13:00:00.000Z',
        },
    )
    assert eho.status_code == 201
    eho_token = client.post(
        '/api/login',
        json={'email': 'creamery-eho@example.test', 'password': eho_password},
    ).json['token']

    config = client.post(
        '/api/areas/creamery/batch-configuration',
        headers=headers(admin),
        json={
            'base_version': 0,
            'fields': [{'id': 'intake-lot', 'label': 'Fictional intake lot', 'type': 'text', 'required': True}],
            'stages': [{'id': 'stage-a', 'label': 'Fictional configurable stage'}],
            'change_note': 'Fictional test field mapping; not a production procedure',
        },
    )
    assert config.status_code == 201
    observed_at = datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    record = {
        'batch_number': 'SYNTH-V2E-001',
        'product': 'Fictional test cheese',
        'make_date': '2027-01-02',
        'responsible_cheesemaker': 'Synthetic Cheesemaker',
        'milk_source': 'Fictional source',
        'milk_quantity': 10.0,
        'milk_unit': 'L',
        'milk_intake_reference': 'SYNTH-MILK-001',
        'measurements': [
            {'kind': 'temperature', 'label': 'Fictional measurement', 'value': 22.5, 'unit': '°C', 'observed_at': observed_at},
            {'kind': 'ph', 'label': 'Fictional pH measurement', 'value': 6.4, 'unit': 'pH', 'observed_at': observed_at},
        ],
        'additions': [{'name': 'Fictional culture', 'quantity': 1, 'unit': 'g', 'observed_at': observed_at}],
        'processing_stages': [{
            'stage_id': 'stage-a',
            'status': 'recorded',
            'notes': 'Fictional observation',
            'started_at': observed_at,
            'completed_at': observed_at,
        }],
        'salting': [{'method': 'Fictional entry', 'quantity': 1, 'unit': 'g', 'observed_at': observed_at}],
        'yield': {'quantity': 1.2, 'unit': 'kg'},
        'maturation_observations': [{'observed_at': observed_at, 'observation': 'Fictional observation'}],
        'deviations': [],
        'corrective_actions': [],
        'status': 'in_progress',
        'custom_fields': {'intake-lot': 'SYNTH-LOT-001'},
        'makesheet_reference': 'Fictional makesheet reference - not supplied',
    }
    created = client.post('/api/areas/creamery/batches', headers=headers(staff_token), json=record)
    assert created.status_code == 201, created.json
    batch_id = created.json['id']
    assert created.json['version'] == 1
    details = client.get(f'/api/areas/creamery/batches/{batch_id}', headers=headers(staff_token)).json
    assert details['versions'][0]['record']['measurements'] == record['measurements']
    assert details['versions'][0]['recorded_by_name'] == 'Synthetic Creamery staff'
    assert [link['link_type'] for link in details['links']] == ['makesheet']
    assert client.get(f'/api/areas/creamery/batches/{batch_id}', headers=headers(eho_token)).status_code == 200
    assert client.post(
        f'/api/areas/creamery/batches/{batch_id}/links',
        headers=headers(staff_token),
        json={'link_type': 'sfbb_record', 'reference': 'Synthetic opening check', 'linked_record_id': 'missing-record'},
    ).status_code == 404

    check_version = create_checklist(client, admin, ctx['second_admin'], area='creamery')
    sfbb = client.post(
        '/api/areas/creamery/records',
        headers=headers(staff_token),
        json={
            'activity': 'opening',
            'checklist_version_id': check_version['id'],
            'data': {'answers': {'q1': {'answer': 'Yes', 'temperature_c': 3, 'note': 'Fictional practice'}}},
        },
    )
    assert sfbb.status_code == 201
    linked_sfbb = client.post(
        f'/api/areas/creamery/batches/{batch_id}/links',
        headers=headers(staff_token),
        json={'link_type': 'sfbb_record', 'reference': 'Synthetic Creamery opening check', 'linked_record_id': sfbb.json['id']},
    )
    assert linked_sfbb.status_code == 201

    inspection = client.post(
        f'/api/areas/creamery/batches/{batch_id}/links',
        headers=headers(staff_token),
        json={'link_type': 'inspection_record', 'reference': 'Fictional inspection report', 'linked_record_id': None},
    )
    assert inspection.status_code == 201
    revision = {**record, 'status': 'awaiting_review'}
    updated = client.post(
        f'/api/areas/creamery/batches/{batch_id}/versions',
        headers=headers(staff_token),
        json={'base_version': 1, 'record': revision},
    )
    assert updated.status_code == 201
    assert updated.json['version'] == 2
    assert client.post(
        f'/api/areas/creamery/batches/{batch_id}/versions',
        headers=headers(staff_token),
        json={'base_version': 1, 'record': revision},
    ).status_code == 409
    assert client.get('/api/areas/creamery/batches', headers=headers(staff_token)).json[0]['version'] == 2

    with sqlite3.connect(ctx['path']) as conn:
        assert conn.execute(
            "SELECT count(*) FROM audit WHERE area_id='creamery' AND event IN ('creamery_batch_created','creamery_batch_version_created','creamery_batch_linked')",
        ).fetchone()[0] == 4
        try:
            conn.execute('UPDATE creamery_batch_versions SET record_json=? WHERE batch_id=?', ('{}', batch_id))
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError('Batch version updates must be blocked')
