import json
import hashlib
import re
import sqlite3
from datetime import datetime, timezone

import server.operations as operations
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
    assert sum(slot['slot_type'] == 'fridge' for slot in slots) == 3
    assert sum(slot['slot_type'] == 'freezer' for slot in slots) == 2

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


def test_inline_boh_one_completion_saves_five_temperatures_atomically(ctx, monkeypatch):
    client = ctx['client']
    owner = ctx['admin']
    reviewer = ctx['second_admin']

    units = [
        ('Meat Fridge', 'Fridge', 0, 5),
        ('Veg Fridge', 'Fridge', 0, 5),
        ('Cheese Fridge', 'Fridge', 0, 5),
        ('Freezer 1', 'Freezer', -25, -15),
        ('Freezer 2', 'Freezer', -25, -15),
    ]
    equipment_ids = {}
    for name, category, low, high in units:
        created = create_equipment(
            client,
            'bistro-boh',
            owner,
            reviewer,
            {
                'name': name,
                'category': category,
                'min_c': low,
                'max_c': high,
                'monitoring_frequency': 'twice daily',
            },
        )
        assert created.status_code == 201
        equipment_ids[name] = created.json['id']

    slots = client.get('/api/areas/bistro-boh/temperature-slots', headers=headers(owner)).json
    names = iter(('Meat Fridge', 'Veg Fridge', 'Cheese Fridge', 'Freezer 1', 'Freezer 2'))
    slot_ids = iter(('fridge-1', 'fridge-2', 'fridge-3', 'freezer-1', 'freezer-2'))
    for slot_id, name in zip(slot_ids, names):
        mapped = client.post(
            f'/api/areas/bistro-boh/temperature-slots/{slot_id}',
            headers=headers(owner),
            json={
                'label': name,
                'equipment_id': equipment_ids[name],
                'confirmed': True,
                'reason': 'Fictional practice mapping',
            },
        )
        assert mapped.status_code == 204

    opening_texts = [
        'Equipment on and functioning; report faults.',
        'Record opening fridge/freezer temperatures and check for faults or damage.',
        'Correctly dosed cleaning chemicals and cloths available.',
        'Hand soap and disposable blue rolls stocked.',
        'Antibacterial treatment of food preparation surfaces before use.',
        'Fridge contents in date.',
        'Dry store checked.',
    ]
    questions = [{
        'id': f'boh-inline-opening-{index + 1}',
        'text': text,
        'instructions': '',
        'recurrence': 'daily',
        'active': True,
        'mandatory': True,
        'temperature': False,
        'temperature_period': 'opening' if index == 1 else None,
        'note': False,
        'photo': False,
        'min': None,
        'max': None,
    } for index, text in enumerate(opening_texts)]
    draft = client.post(
        '/api/areas/bistro-boh/checklists/opening',
        headers=headers(owner),
        json={'base_version': 0, 'questions': questions, 'change': 'Fictional inline BOH opening proposal'},
    )
    assert draft.status_code == 202
    approved = approve_draft(client, 'bistro-boh', draft.json['id'], owner, reviewer)
    version_id = approved['id']
    temperatures = [
        {'equipment_id': equipment_ids['Meat Fridge'], 'temperature_c': 3.4, 'reading_confirmed': True},
        {'equipment_id': equipment_ids['Veg Fridge'], 'temperature_c': 2.8, 'reading_confirmed': True},
        {'equipment_id': equipment_ids['Cheese Fridge'], 'temperature_c': 4.1, 'reading_confirmed': True},
        {'equipment_id': equipment_ids['Freezer 1'], 'temperature_c': -18.6, 'reading_confirmed': True},
        {'equipment_id': equipment_ids['Freezer 2'], 'temperature_c': -19.2, 'reading_confirmed': True},
    ]
    answers = {question['id']: {'answer': 'Yes'} for question in questions}
    payload = {
        'activity': 'opening',
        'checklist_version_id': version_id,
        'submission_id': 'fictional-inline-opening-1',
        'data': {'answers': answers, 'temperatures': temperatures},
        'corrective_action': '',
    }
    outside = [dict(item) for item in temperatures]
    outside[0]['temperature_c'] = 8.0
    unreported_outside = {
        **payload,
        'submission_id': 'fictional-inline-opening-unreported',
        'data': {'answers': answers, 'temperatures': outside},
    }
    assert client.post('/api/areas/bistro-boh/records', headers=headers(owner), json=unreported_outside).status_code == 400
    latest = operations.get_latest
    calls = 0

    def changed_equipment(conn, area, kind):
        nonlocal calls
        calls += 1
        version = latest(conn, area, kind)
        if calls == 2:
            conn.execute('UPDATE equipment SET max_c=? WHERE id=?', (2, equipment_ids['Meat Fridge']))
        return version

    with monkeypatch.context() as patch:
        patch.setattr(operations, 'get_latest', changed_equipment)
        stale = client.post('/api/areas/bistro-boh/records', headers=headers(owner), json=payload)
        assert stale.status_code == 409
    with sqlite3.connect(ctx['path']) as conn:
        assert conn.execute("SELECT COUNT(*) FROM records WHERE activity='temperature'").fetchone()[0] == 0

    saved = client.post('/api/areas/bistro-boh/records', headers=headers(owner), json=payload)
    assert saved.status_code == 201, saved.json
    assert saved.json['passed'] is True
    retry = client.post('/api/areas/bistro-boh/records', headers=headers(owner), json=payload)
    assert retry.status_code == 409

    today = datetime.now().date().isoformat()
    rows = client.get(
        '/api/areas/bistro-boh/records',
        headers=headers(owner),
        query_string={'from': today, 'to': today},
    ).json['records']
    saved_temperatures = [row for row in rows if row['activity'] == 'temperature']
    assert len(saved_temperatures) == 5
    assert {row['data']['equipment_name_at_reading'] for row in saved_temperatures} == set(equipment_ids)
    assert {round(row['data']['temperature_c'], 1) for row in saved_temperatures} >= {-18.6, -19.2}
    opening = next(row for row in rows if row['id'] == saved.json['id'])
    assert opening['equipment_id'] is None
    assert opening['reading_day'] is None

    closing_questions = [
        {**question, 'temperature_period': 'closing' if index == 1 else None}
        for index, question in enumerate(questions)
    ]
    draft = client.post(
        '/api/areas/bistro-boh/checklists/closing',
        headers=headers(owner),
        json={'base_version': 0, 'questions': closing_questions, 'change': 'Fictional closing proposal'},
    )
    assert draft.status_code == 202
    closing_version = approve_draft(client, 'bistro-boh', draft.json['id'], owner, reviewer)
    exception = {
        'problem': 'Fictional warm fridge',
        'affected': 'Fictional equipment',
        'follow_up': 'Recheck temperature',
        'follow_up_status': 'outstanding',
    }
    outside[0] = {**outside[0], 'exception': exception, 'corrective_action': 'Investigate the unit'}
    closing_payload = {
        'activity': 'closing',
        'checklist_version_id': closing_version['id'],
        'submission_id': 'fictional-inline-closing-exception',
        'data': {'answers': answers, 'temperatures': outside, 'exception': exception},
        'corrective_action': 'See individual corrective action',
    }
    closing = client.post('/api/areas/bistro-boh/records', headers=headers(owner), json=closing_payload)
    assert closing.status_code == 201, closing.json
    assert closing.json['passed'] is False
    rows = client.get(
        '/api/areas/bistro-boh/records',
        headers=headers(owner),
        query_string={'from': today, 'to': today},
    ).json['records']
    failed_reading = next(row for row in rows if row['activity'] == 'temperature'
                          and row['reading_period'] == 'closing'
                          and row['equipment_id'] == equipment_ids['Meat Fridge'])
    assert failed_reading['passed'] == 0
    assert failed_reading['data']['exception']['follow_up_status'] == 'outstanding'
    assert len([row for row in rows if row['activity'] == 'temperature']) == 10

    missing = {**payload, 'submission_id': 'fictional-inline-opening-missing', 'data': {'answers': answers, 'temperatures': temperatures[:4]}}
    assert client.post('/api/areas/bistro-boh/records', headers=headers(owner), json=missing).status_code == 400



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
        json={'base_version': 1, 'record': revision, 'correction_reason': 'Synthetic test correction'},
    )
    assert updated.status_code == 201
    assert updated.json['version'] == 2
    assert client.post(
        f'/api/areas/creamery/batches/{batch_id}/versions',
        headers=headers(staff_token),
        json={'base_version': 1, 'record': revision, 'correction_reason': 'Synthetic test correction'},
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


def test_creamery_recipe_template_versions_traceability_review_and_pdf(ctx, tmp_path, monkeypatch):
    client = ctx['client']
    admin = ctx['admin']
    staff_password = 'synthetic-v2h-creamery-staff-password'
    created_staff = client.post('/api/users', headers=headers(admin), json={
        'email': 'v2h-creamery-staff@example.test', 'display_name': 'Synthetic V2-H cheesemaker',
        'role': 'staff', 'password': staff_password, 'areas': ['creamery'],
    })
    assert created_staff.status_code == 201
    staff = client.post('/api/login', json={
        'email': 'v2h-creamery-staff@example.test', 'password': staff_password,
    }).json['token']
    assert client.get('/api/areas/bistro-foh/makesheet-templates', headers=headers(admin)).status_code == 404
    assert client.get('/api/areas/creamery/makesheet-templates', headers=headers(staff)).json == []

    def save_template(name, milk_type, recipe_name, key=None, version=0, notes='Synthetic recipe template'):
        response = client.post('/api/areas/creamery/makesheet-templates', headers=headers(admin), json={
            'template_key': key, 'base_version': version,
            'cheese_type': {
                'name': name, 'description': 'Synthetic cheese type for tests', 'milk_type': milk_type,
                'texture': 'Synthetic', 'flavor_profile': 'Synthetic', 'aging_time_min': 7, 'aging_time_max': 30,
            },
            'recipe': {
                'name': recipe_name, 'description': 'Fictional test recipe', 'yield_amount': 2,
                'yield_unit': 'kg', 'difficulty_level': 2, 'total_time_minutes': 90, 'notes': notes,
            },
            'ingredients': [{
                'name': 'Synthetic starter culture', 'category': 'culture', 'unit': 'g', 'quantity': 1.5,
                'preparation_notes': '', 'optional': False, 'substitution_notes': '',
            }],
            'process_steps': [{
                'title': 'Fictional vat stage', 'description': 'Synthetic operation for test only',
                'estimated_time_minutes': 25, 'temperature_target_celsius': 31.5,
                'temperature_tolerance': 0.5, 'humidity_target_percent': None, 'humidity_tolerance': None,
                'ph_target': 6.4, 'ph_tolerance': 0.1, 'substeps': ['Synthetic substep'],
            }],
        })
        assert response.status_code == 201, response.json
        return response.json

    template = save_template('Synthetic curd cheese', 'Synthetic goat milk', 'Synthetic curd recipe')
    other = save_template('Synthetic pressed cheese', 'Synthetic cow milk', 'Synthetic pressed recipe')
    same_type_recipe = save_template('Synthetic curd cheese', 'Synthetic goat milk', 'Synthetic second curd recipe')
    assert template['recipe_id'] != other['recipe_id']
    assert template['cheese_type_id'] == same_type_recipe['cheese_type_id']
    assert template['cheese_type']['name'] == 'Synthetic curd cheese'
    assert template['ingredients'][0]['name'] == 'Synthetic starter culture'
    assert template['process_steps'][0]['substeps'][0]['description'] == 'Synthetic substep'

    observed_at = datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    record = {
        'batch_number': 'SYNTH-V2H-001', 'product': template['name'], 'make_date': '2027-01-02',
        'responsible_cheesemaker': 'Synthetic V2-H cheesemaker', 'milk_source': 'Synthetic farm source',
        'milk_quantity': 18.0, 'milk_unit': 'L', 'milk_intake_reference': 'SYNTH-INTAKE-001',
        'milk_lot': 'SYNTH-MILK-LOT-001',
        'pasteurisation': {'treatment': 'Synthetic heat treatment', 'actual_temperature_c': 63.0,
                           'started_at': observed_at, 'completed_at': observed_at, 'notes': 'Synthetic test only'},
        'measurements': [
            {'kind': 'temperature', 'label': 'Fictional vat stage temperature', 'value': 31.4, 'unit': 'C', 'observed_at': observed_at},
            {'kind': 'ph', 'label': 'Fictional vat stage pH', 'value': 6.35, 'unit': 'pH', 'observed_at': observed_at},
        ],
        'additions': [{'name': 'Synthetic starter culture', 'quantity': 1.5, 'unit': 'g',
                       'observed_at': observed_at, 'lot_number': 'SYNTH-CULTURE-LOT-001', 'category': 'culture'}],
        'processing_stages': [{'stage_id': template['process_steps'][0]['step_id'], 'status': 'recorded',
                                'notes': 'Synthetic actual stage note', 'started_at': observed_at, 'completed_at': observed_at}],
        'salting': [], 'yield': {'quantity': 1.2, 'unit': 'kg'}, 'number_of_cheeses': 3,
        'batch_losses': [{'quantity': 0.1, 'unit': 'kg', 'reason': 'Synthetic loss entry', 'recorded_at': observed_at}],
        'ageing_location': 'Synthetic ageing room A',
        'rind_treatments': [{'treatment': 'Synthetic rind treatment', 'observed_at': observed_at, 'notes': 'Synthetic test only'}],
        'maturation_observations': [{'observed_at': observed_at, 'observation': 'Synthetic maturation note'}],
        'deviations': [{'observed_at': observed_at, 'description': 'Synthetic deviation'}],
        'corrective_actions': [{'recorded_at': observed_at, 'action': 'Synthetic corrective action'}],
        'status': 'awaiting_review', 'custom_fields': {}, 'makesheet_reference': 'Synthetic source sheet reference',
    }
    missing_reading = json.loads(json.dumps(record))
    missing_reading['measurements'] = [item for item in missing_reading['measurements'] if item['kind'] != 'temperature']
    assert client.post('/api/areas/creamery/batches', headers=headers(staff), json={
        **missing_reading, 'recipe_template_id': template['recipe_id'],
    }).status_code == 400
    out_of_tolerance = json.loads(json.dumps(record))
    out_of_tolerance['measurements'][0]['value'] = 35.0
    out_of_tolerance['deviations'] = []
    out_of_tolerance['corrective_actions'] = []
    assert client.post('/api/areas/creamery/batches', headers=headers(staff), json={
        **out_of_tolerance, 'recipe_template_id': template['recipe_id'],
    }).status_code == 400
    missing_lot = json.loads(json.dumps(record))
    missing_lot['additions'][0]['lot_number'] = ''
    assert client.post('/api/areas/creamery/batches', headers=headers(staff), json={
        **missing_lot, 'recipe_template_id': template['recipe_id'],
    }).status_code == 400
    created = client.post('/api/areas/creamery/batches', headers=headers(staff), json={
        **record, 'recipe_template_id': template['recipe_id'],
    })
    assert created.status_code == 201, created.json
    batch_id = created.json['id']

    revised_template = save_template('Synthetic curd cheese', 'Synthetic goat milk', 'Synthetic curd recipe',
                                     template['template_key'], 1, 'Synthetic revised template')
    assert revised_template['version'] == 2
    detail = client.get(f'/api/areas/creamery/batches/{batch_id}', headers=headers(staff)).json
    assert detail['versions'][0]['recipe_template_id'] == template['recipe_id']
    assert detail['versions'][0]['record']['milk_lot'] == 'SYNTH-MILK-LOT-001'
    assert detail['versions'][0]['record']['number_of_cheeses'] == 3
    assert client.post(f'/api/areas/creamery/batches/{batch_id}/versions', headers=headers(staff), json={
        'base_version': 1, 'record': record,
    }).status_code == 400
    corrected = {**record, 'status': 'awaiting_review'}
    correction = client.post(f'/api/areas/creamery/batches/{batch_id}/versions', headers=headers(staff), json={
        'base_version': 1, 'record': corrected, 'correction_reason': 'Synthetic version correction',
    })
    assert correction.status_code == 201 and correction.json['version'] == 2
    detail = client.get(f'/api/areas/creamery/batches/{batch_id}', headers=headers(staff)).json
    assert len(detail['versions']) == 2 and detail['versions'][0]['recipe_template_id'] == template['recipe_id']
    assert detail['versions'][1]['correction_reason'] == 'Synthetic version correction'
    assert client.post(f'/api/areas/creamery/batches/{batch_id}/reviews', headers=headers(staff), json={
        'outcome': 'reviewed', 'comments': 'Unauthorised test review',
    }).status_code == 403
    reviewed = client.post(f'/api/areas/creamery/batches/{batch_id}/reviews', headers=headers(admin), json={
        'outcome': 'requires_follow_up', 'comments': 'Synthetic owner review finding',
    })
    assert reviewed.status_code == 201
    detail = client.get(f'/api/areas/creamery/batches/{batch_id}', headers=headers(staff)).json
    assert detail['reviews'][0]['outcome'] == 'requires_follow_up'

    monkeypatch.setenv('FOOD_HUB_ARCHIVE_DIR', str(tmp_path/'inspection-folder'))
    archived = client.post('/api/areas/creamery/archives/generate', headers=headers(admin), json={
        'document_type': 'creamery_makesheet', 'source_record_id': batch_id, 'source_version': 2,
    })
    assert archived.status_code == 201, archived.json
    pdf = client.get(f"/api/archives/{archived.json['id']}/download", headers=headers(admin))
    assert pdf.status_code == 200 and pdf.data.startswith(b'%PDF-1.4')
    assert hashlib.sha256(pdf.data).hexdigest() == archived.json['sha256']
    assert archived.json['version'] == 1
    pdf_text = b' '.join(re.findall(rb'\((.*?)\) Tj', pdf.data))
    for visible in (b'SYNTH-V2H-001', b'Synthetic curd cheese', b'SYNTH-MILK-LOT-001',
                    b'SYNTH-CULTURE-LOT-001', b'31.4 C', b'6.35 pH', b'Manager review:',
                    b'requires_follow_up', b'Synthetic owner review finding', b'Synthetic rind treatment',
                    b'Synthetic version correction'):
        assert visible in pdf_text
    assert client.post('/api/areas/bistro-foh/archives/generate', headers=headers(admin), json={
        'document_type': 'creamery_makesheet', 'source_record_id': batch_id, 'source_version': 2,
    }).status_code == 404
