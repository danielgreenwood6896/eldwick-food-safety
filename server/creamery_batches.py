"""Configurable, append-only Creamery makesheet-linked batch records."""
import json
import math
import sqlite3
from datetime import date, datetime

from flask import Blueprint, g, jsonify, request

from .core import audit, auth, can_area, db, dump, fail, uid

creamery_batches = Blueprint('creamery_batches', __name__)
BATCH_STATUSES = {'in_progress', 'on_hold', 'awaiting_review'}
FIELD_TYPES = {'text', 'number', 'temperature', 'ph', 'date', 'time', 'datetime'}


def body():
    value = request.get_json(silent=True)
    return value if isinstance(value, dict) else {}


def allowed(write=False, manage=False):
    if not can_area(db(), g.user, 'creamery'):
        return False
    if manage:
        return g.user['role'] in ('admin', 'manager')
    if write:
        return g.user['role'] in ('admin', 'manager', 'staff')
    return True


def text(value, maximum=1000, required=True):
    return isinstance(value, str) and (not required or bool(value.strip())) and len(value.strip()) <= maximum


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def valid_datetime(value, required=True):
    if not isinstance(value, str):
        return not required and value is None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def valid_date(value):
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def latest_config(conn):
    return conn.execute(
        'SELECT * FROM creamery_batch_configs ORDER BY version DESC LIMIT 1'
    ).fetchone()


def config_values(fields, stages):
    if not isinstance(fields, list) or len(fields) > 100:
        return None
    if not isinstance(stages, list) or len(stages) > 100:
        return None
    seen = set()
    for field in fields:
        if not isinstance(field, dict) or set(field) != {'id', 'label', 'type', 'required'}:
            return None
        ident = field['id']
        if not isinstance(ident, str) or not text(ident, 80) or ident in seen or not text(field['label'], 120):
            return None
        if not isinstance(field['type'], str) or field['type'] not in FIELD_TYPES or not isinstance(field['required'], bool):
            return None
        seen.add(ident)
    seen.clear()
    for stage in stages:
        if not isinstance(stage, dict) or set(stage) != {'id', 'label'}:
            return None
        ident = stage['id']
        if not isinstance(ident, str) or not text(ident, 80) or ident in seen or not text(stage['label'], 120):
            return None
        seen.add(ident)
    return fields, stages


def valid_entries(items, maximum, required_fields, allowed_fields):
    if not isinstance(items, list) or len(items) > maximum:
        return False
    for item in items:
        if not isinstance(item, dict) or not required_fields.issubset(item) or set(item) - allowed_fields:
            return False
    return True


def validate_record(value, config, process_template_id=None):
    fields = {
        'batch_number', 'product', 'make_date', 'responsible_cheesemaker',
        'milk_source', 'milk_quantity', 'milk_unit', 'milk_intake_reference',
        'measurements', 'additions', 'processing_stages', 'salting',
        'yield', 'maturation_observations', 'deviations', 'corrective_actions',
        'status', 'custom_fields', 'makesheet_reference',
    }
    optional_fields = {'milk_lot', 'pasteurisation', 'number_of_cheeses', 'batch_losses', 'ageing_location', 'rind_treatments'}
    if not isinstance(value, dict) or not fields.issubset(value) or set(value) - fields - optional_fields:
        return False
    for key, limit in (
        ('batch_number', 100), ('product', 200), ('responsible_cheesemaker', 200),
        ('milk_source', 300), ('milk_unit', 40), ('milk_intake_reference', 200),
    ):
        if not text(value[key], limit):
            return False
    if not valid_date(value['make_date']) or not number(value['milk_quantity']) or value['milk_quantity'] <= 0:
        return False
    if value['status'] not in BATCH_STATUSES:
        return False
    if not text(value['makesheet_reference'], 500, required=False):
        return False
    if 'milk_lot' in value and not text(value['milk_lot'], 200, required=False):
        return False
    if 'ageing_location' in value and not text(value['ageing_location'], 200, required=False):
        return False
    if 'number_of_cheeses' in value and value['number_of_cheeses'] is not None and (
        isinstance(value['number_of_cheeses'], bool) or not isinstance(value['number_of_cheeses'], int)
        or value['number_of_cheeses'] < 0
    ):
        return False
    pasteurisation = value.get('pasteurisation')
    if pasteurisation is not None:
        keys = {'treatment', 'actual_temperature_c', 'started_at', 'completed_at', 'notes'}
        if not isinstance(pasteurisation, dict) or set(pasteurisation) != keys:
            return False
        if (not text(pasteurisation['treatment'], 120)
                or not text(pasteurisation['notes'], 2000, required=False)
                or (pasteurisation['actual_temperature_c'] is not None and not number(pasteurisation['actual_temperature_c']))
                or not valid_datetime(pasteurisation['started_at'], required=False)
                or not valid_datetime(pasteurisation['completed_at'], required=False)):
            return False
    losses = value.get('batch_losses', [])
    if not isinstance(losses, list) or len(losses) > 200:
        return False
    for loss in losses:
        if (not isinstance(loss, dict) or set(loss) != {'quantity', 'unit', 'reason', 'recorded_at'}
                or not number(loss['quantity']) or loss['quantity'] <= 0 or not text(loss['unit'], 40)
                or not text(loss['reason'], 1000) or not valid_datetime(loss['recorded_at'])):
            return False
    rind_treatments = value.get('rind_treatments', [])
    if not isinstance(rind_treatments, list) or len(rind_treatments) > 200:
        return False
    for treatment in rind_treatments:
        if (not isinstance(treatment, dict) or set(treatment) != {'treatment', 'observed_at', 'notes'}
                or not text(treatment['treatment'], 500) or not valid_datetime(treatment['observed_at'])
                or not text(treatment['notes'], 2000, required=False)):
            return False

    measurements = value['measurements']
    if not isinstance(measurements, list) or len(measurements) > 500:
        return False
    for item in measurements:
        if not isinstance(item, dict) or set(item) != {'kind', 'label', 'value', 'unit', 'observed_at'}:
            return False
        if item['kind'] not in ('temperature', 'ph', 'other') or not text(item['label'], 200):
            return False
        if not number(item['value']) or not text(item['unit'], 40) or not valid_datetime(item['observed_at']):
            return False

    additions = value['additions']
    if not isinstance(additions, list) or len(additions) > 200:
        return False
    for item in additions:
        if not isinstance(item, dict) or not {'name', 'quantity', 'unit', 'observed_at'}.issubset(item) or set(item) - {'name', 'quantity', 'unit', 'observed_at', 'lot_number', 'category'}:
            return False
        if not text(item['name'], 200) or not number(item['quantity']) or item['quantity'] <= 0:
            return False
        if not text(item['unit'], 40) or not valid_datetime(item['observed_at']):
            return False
        if 'lot_number' in item and not text(item['lot_number'], 200, required=False):
            return False
        if 'category' in item and not text(item['category'], 100, required=False):
            return False

    configured_stages = {stage['id'] for stage in json.loads(config['stages'])} if config else set()
    if process_template_id:
        configured_stages.update(row['step_id'] for row in db().execute(
            'SELECT step_id FROM cf_process_steps WHERE process_template_id=?', (process_template_id,),
        ))
    stages = value['processing_stages']
    if not isinstance(stages, list) or len(stages) > 100:
        return False
    seen_stages = set()
    for stage in stages:
        if not isinstance(stage, dict) or set(stage) != {'stage_id', 'status', 'notes', 'started_at', 'completed_at'}:
            return False
        if not isinstance(stage['stage_id'], str):
            return False
        if stage['stage_id'] not in configured_stages or stage['stage_id'] in seen_stages:
            return False
        if stage['status'] not in ('not_started', 'in_progress', 'recorded', 'not_applicable'):
            return False
        if not text(stage['notes'], 2000, required=False):
            return False
        if not valid_datetime(stage['started_at'], required=False) or not valid_datetime(stage['completed_at'], required=False):
            return False
        seen_stages.add(stage['stage_id'])

    if process_template_id:
        required_ingredients = db().execute(
            'SELECT i.name FROM cf_recipe_ingredients ri JOIN cf_ingredients i ON i.ingredient_id=ri.ingredient_id '
            'JOIN cf_process_templates p ON p.recipe_id=ri.recipe_id WHERE p.process_template_id=? AND ri.is_optional=0',
            (process_template_id,),
        ).fetchall()
        actual = {item['name'].strip().casefold(): item for item in additions}
        for required in required_ingredients:
            entry = actual.get(required['name'].casefold())
            if not entry or not text(entry.get('lot_number'), 200):
                return False

    salting = value['salting']
    if not isinstance(salting, list) or len(salting) > 100:
        return False
    for item in salting:
        if not isinstance(item, dict) or set(item) != {'method', 'quantity', 'unit', 'observed_at'}:
            return False
        if not text(item['method'], 200) or not number(item['quantity']) or item['quantity'] <= 0:
            return False
        if not text(item['unit'], 40) or not valid_datetime(item['observed_at']):
            return False

    yield_data = value['yield']
    if yield_data is not None and (
        not isinstance(yield_data, dict) or set(yield_data) != {'quantity', 'unit'}
        or not number(yield_data['quantity']) or yield_data['quantity'] < 0
        or not text(yield_data['unit'], 40)
    ):
        return False
    if not valid_entries(value['maturation_observations'], 500, {'observed_at', 'observation'}, {'observed_at', 'observation', 'reference'}):
        return False
    if any(
        not valid_datetime(item['observed_at']) or not text(item['observation'], 2000)
        or ('reference' in item and not text(item['reference'], 500, required=False))
        for item in value['maturation_observations']
    ):
        return False
    if not valid_entries(value['deviations'], 200, {'observed_at', 'description'}, {'observed_at', 'description', 'reference'}):
        return False
    if any(
        not valid_datetime(item['observed_at']) or not text(item['description'], 2000)
        or ('reference' in item and not text(item['reference'], 500, required=False))
        for item in value['deviations']
    ):
        return False
    if not valid_entries(value['corrective_actions'], 200, {'recorded_at', 'action'}, {'recorded_at', 'action', 'linked_deviation'}):
        return False
    if any(
        not valid_datetime(item['recorded_at']) or not text(item['action'], 2000)
        or ('linked_deviation' in item and not text(item['linked_deviation'], 200, required=False))
        for item in value['corrective_actions']
    ):
        return False
    if process_template_id:
        stage_status = {stage['stage_id']: stage['status'] for stage in stages}
        process_steps = db().execute(
            'SELECT * FROM cf_process_steps WHERE process_template_id=? ORDER BY step_number',
            (process_template_id,),
        ).fetchall()
        outside_tolerance = False
        for step in process_steps:
            if stage_status.get(step['step_id']) != 'recorded':
                continue
            for kind, target_key, tolerance_key, label_suffix in (
                ('temperature', 'temperature_target_celsius', 'temperature_tolerance', ' temperature'),
                ('ph', 'ph_target', 'ph_tolerance', ' pH'),
            ):
                target = step[target_key]
                if target is None:
                    continue
                matching = [item for item in measurements if item['kind'] == kind and item['label'] == step['title']+label_suffix]
                if not matching:
                    return False
                tolerance = step[tolerance_key]
                if tolerance is not None and any(abs(item['value']-target) > tolerance for item in matching):
                    outside_tolerance = True
        if outside_tolerance and (not value['deviations'] or not value['corrective_actions']):
            return False

    custom_fields = value['custom_fields']
    if not isinstance(custom_fields, dict):
        return False
    definitions = {field['id']: field for field in json.loads(config['fields'])} if config else {}
    if set(custom_fields) - definitions.keys():
        return False
    for ident, definition in definitions.items():
        item = custom_fields.get(ident)
        if definition['required'] and item in (None, ''):
            return False
        if item in (None, ''):
            continue
        if definition['type'] in ('number', 'temperature', 'ph') and not number(item):
            return False
        if definition['type'] == 'date' and not valid_date(item):
            return False
        if definition['type'] == 'datetime' and not valid_datetime(item):
            return False
        if definition['type'] in ('text', 'time') and not text(item, 2000):
            return False
    return True


def read_latest(conn, batch_id):
    return conn.execute(
        'SELECT * FROM creamery_batch_versions WHERE batch_id=? ORDER BY version DESC LIMIT 1',
        (batch_id,),
    ).fetchone()


def create_makesheet_link(conn, batch_id, reference, actor):
    if not reference:
        return
    if conn.execute(
        "SELECT 1 FROM creamery_batch_links WHERE batch_id=? AND link_type='makesheet' AND reference=?",
        (batch_id, reference),
    ).fetchone():
        return
    conn.execute(
        'INSERT INTO creamery_batch_links(id,batch_id,link_type,reference,linked_by) VALUES(?,?,?,?,?)',
        (uid(), batch_id, 'makesheet', reference, actor),
    )


def optional_nonnegative(value):
    return value is None or (number(value) and value >= 0)


def serialize_recipe_template(conn, row):
    recipe = dict(row)
    recipe['cheese_type'] = dict(conn.execute(
        'SELECT * FROM cf_cheese_types WHERE cheese_type_id=?', (row['cheese_type_id'],),
    ).fetchone())
    recipe['ingredients'] = [dict(item) for item in conn.execute(
        'SELECT ri.*,i.name,i.category,i.units_of_measure FROM cf_recipe_ingredients ri '
        'JOIN cf_ingredients i ON i.ingredient_id=ri.ingredient_id WHERE ri.recipe_id=? ORDER BY i.name',
        (row['recipe_id'],),
    )]
    process = conn.execute(
        'SELECT * FROM cf_process_templates WHERE recipe_id=? ORDER BY created_at DESC,process_template_id LIMIT 1',
        (row['recipe_id'],),
    ).fetchone()
    recipe['process_template'] = dict(process) if process else None
    recipe['process_steps'] = []
    if process:
        for step in conn.execute(
            'SELECT * FROM cf_process_steps WHERE process_template_id=? ORDER BY step_number',
            (process['process_template_id'],),
        ):
            item = dict(step)
            item['substeps'] = [dict(substep) for substep in conn.execute(
                'SELECT * FROM cf_substeps WHERE step_id=? ORDER BY substep_number', (step['step_id'],),
            )]
            recipe['process_steps'].append(item)
    return recipe


@creamery_batches.get('/areas/creamery/makesheet-templates')
@auth
def list_makesheet_templates():
    if not allowed():
        return fail('Forbidden', 403)
    conn = db()
    rows = conn.execute(
        'SELECT r.* FROM cf_recipes r WHERE r.version=(SELECT MAX(r2.version) FROM cf_recipes r2 WHERE r2.template_key=r.template_key) '
        'ORDER BY r.name COLLATE NOCASE,r.recipe_id'
    ).fetchall()
    return jsonify([serialize_recipe_template(conn, row) for row in rows])


@creamery_batches.post('/areas/creamery/makesheet-templates')
@auth
def save_makesheet_template():
    if not allowed(manage=True):
        return fail('Forbidden', 403)
    data = body()
    required = {'template_key', 'base_version', 'cheese_type', 'recipe', 'ingredients', 'process_steps'}
    if set(data) != required:
        return fail('Invalid makesheet template')
    template_key = data['template_key']
    base_version = data['base_version']
    if template_key is not None and not text(template_key, 100):
        return fail('Invalid template identity')
    if isinstance(base_version, bool) or not isinstance(base_version, int) or base_version < 0:
        return fail('Invalid template version')
    cheese = data['cheese_type']
    cheese_keys = {'name', 'description', 'milk_type', 'texture', 'flavor_profile', 'aging_time_min', 'aging_time_max'}
    if not isinstance(cheese, dict) or set(cheese) != cheese_keys:
        return fail('Invalid cheese type')
    for key, maximum in (('name', 160), ('description', 2000), ('milk_type', 100), ('texture', 100), ('flavor_profile', 500)):
        if not text(cheese[key], maximum, required=key in ('name', 'milk_type')):
            return fail('Invalid cheese type fields')
    if not optional_nonnegative(cheese['aging_time_min']) or not optional_nonnegative(cheese['aging_time_max']):
        return fail('Aging duration must be a non-negative number of days')
    if cheese['aging_time_min'] is not None and cheese['aging_time_max'] is not None and cheese['aging_time_min'] > cheese['aging_time_max']:
        return fail('Maximum aging time cannot be below minimum aging time')

    recipe = data['recipe']
    recipe_keys = {'name', 'description', 'yield_amount', 'yield_unit', 'difficulty_level', 'total_time_minutes', 'notes'}
    if not isinstance(recipe, dict) or set(recipe) != recipe_keys:
        return fail('Invalid recipe template')
    for key, maximum in (('name', 160), ('description', 3000), ('yield_unit', 40), ('notes', 3000)):
        if not text(recipe[key], maximum, required=key == 'name'):
            return fail('Invalid recipe template fields')
    if not optional_nonnegative(recipe['yield_amount']) or not optional_nonnegative(recipe['total_time_minutes']):
        return fail('Recipe yield and duration must be non-negative')
    if recipe['difficulty_level'] is not None and (isinstance(recipe['difficulty_level'], bool) or not isinstance(recipe['difficulty_level'], int) or not 1 <= recipe['difficulty_level'] <= 5):
        return fail('Recipe difficulty must be between 1 and 5')

    ingredients = data['ingredients']
    if not isinstance(ingredients, list) or len(ingredients) > 100:
        return fail('Invalid recipe ingredients')
    for item in ingredients:
        keys = {'name', 'category', 'unit', 'quantity', 'preparation_notes', 'optional', 'substitution_notes'}
        if not isinstance(item, dict) or set(item) != keys:
            return fail('Invalid recipe ingredient')
        if (not text(item['name'], 160) or not text(item['category'], 100, required=False)
                or not text(item['unit'], 40) or not number(item['quantity']) or item['quantity'] <= 0
                or not text(item['preparation_notes'], 1000, required=False)
                or not text(item['substitution_notes'], 1000, required=False)
                or not isinstance(item['optional'], bool)):
            return fail('Invalid recipe ingredient fields')

    steps = data['process_steps']
    step_keys = {'title', 'description', 'estimated_time_minutes', 'temperature_target_celsius',
                 'temperature_tolerance', 'humidity_target_percent', 'humidity_tolerance', 'ph_target',
                 'ph_tolerance', 'substeps'}
    if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
        return fail('At least one process step is required')
    for step in steps:
        if not isinstance(step, dict) or set(step) != step_keys or not text(step['title'], 160):
            return fail('Invalid process step')
        if not text(step['description'], 2000, required=False):
            return fail('Invalid process step description')
        if not optional_nonnegative(step['estimated_time_minutes']):
            return fail('Estimated step time must be non-negative')
        if any(not optional_nonnegative(step[key]) for key in (
            'temperature_tolerance', 'humidity_tolerance', 'ph_tolerance',
        )):
            return fail('Process tolerances must be non-negative')
        for key in ('temperature_target_celsius', 'humidity_target_percent', 'ph_target'):
            if step[key] is not None and not number(step[key]):
                return fail('Process targets must be numeric or left blank')
        if step['humidity_target_percent'] is not None and not 0 <= step['humidity_target_percent'] <= 100:
            return fail('Humidity target must be between 0 and 100 percent')
        if step['ph_target'] is not None and not 0 <= step['ph_target'] <= 14:
            return fail('pH target must be between 0 and 14')
        if not isinstance(step['substeps'], list) or len(step['substeps']) > 50 or any(not text(value, 500) for value in step['substeps']):
            return fail('Invalid process substeps')

    conn = db()
    conn.execute('BEGIN IMMEDIATE')
    try:
        previous = conn.execute(
            'SELECT * FROM cf_recipes WHERE template_key=? ORDER BY version DESC LIMIT 1',
            (template_key,),
        ).fetchone() if template_key else None
        version = previous['version'] if previous else 0
        if version != base_version:
            conn.rollback()
            return fail('Recipe template changed; refresh before saving', 409)
        if previous:
            cheese_row = conn.execute('SELECT * FROM cf_cheese_types WHERE cheese_type_id=?', (previous['cheese_type_id'],)).fetchone()
            if any(cheese[key] != cheese_row[column] for key, column in (
                ('name', 'name'), ('description', 'description'), ('milk_type', 'milk_type'),
                ('texture', 'texture'), ('flavor_profile', 'flavor_profile'),
                ('aging_time_min', 'aging_time_min'), ('aging_time_max', 'aging_time_max'),
            )):
                conn.rollback()
                return fail('A recipe revision cannot change its immutable cheese type', 409)
            cheese_id = previous['cheese_type_id']
            key = template_key
        else:
            key = uid()
            cheese_row = conn.execute('SELECT * FROM cf_cheese_types WHERE name=? COLLATE NOCASE', (cheese['name'].strip(),)).fetchone()
            if cheese_row:
                if any(cheese[key] != cheese_row[column] for key, column in (
                    ('description', 'description'), ('milk_type', 'milk_type'), ('texture', 'texture'),
                    ('flavor_profile', 'flavor_profile'), ('aging_time_min', 'aging_time_min'),
                    ('aging_time_max', 'aging_time_max'),
                )):
                    conn.rollback()
                    return fail('This cheese type already has different immutable characteristics', 409)
                cheese_id = cheese_row['cheese_type_id']
            else:
                cheese_id = uid()
                conn.execute(
                    'INSERT INTO cf_cheese_types(cheese_type_id,name,description,milk_type,texture,flavor_profile,aging_time_min,aging_time_max,created_by) VALUES(?,?,?,?,?,?,?,?,?)',
                    (cheese_id, cheese['name'].strip(), cheese['description'].strip(), cheese['milk_type'].strip(),
                     cheese['texture'].strip(), cheese['flavor_profile'].strip(), cheese['aging_time_min'],
                     cheese['aging_time_max'], g.user['id']),
                )
        recipe_id = uid()
        next_version = version + 1
        conn.execute(
            'INSERT INTO cf_recipes(recipe_id,template_key,cheese_type_id,name,description,yield_amount,yield_unit,difficulty_level,total_time_minutes,notes,version,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (recipe_id, key, cheese_id, recipe['name'].strip(), recipe['description'].strip(), recipe['yield_amount'],
             recipe['yield_unit'].strip(), recipe['difficulty_level'], recipe['total_time_minutes'],
             recipe['notes'].strip(), next_version, g.user['id']),
        )
        for item in ingredients:
            existing = conn.execute('SELECT * FROM cf_ingredients WHERE name=? COLLATE NOCASE', (item['name'].strip(),)).fetchone()
            if existing and (existing['category'] != item['category'].strip() or existing['units_of_measure'] != item['unit'].strip()):
                conn.rollback()
                return fail(f"Ingredient catalog entry conflicts for {item['name']}; use a distinct name", 409)
            ingredient_id = existing['ingredient_id'] if existing else uid()
            if not existing:
                conn.execute(
                    'INSERT INTO cf_ingredients(ingredient_id,name,category,units_of_measure,created_by) VALUES(?,?,?,?,?)',
                    (ingredient_id, item['name'].strip(), item['category'].strip(), item['unit'].strip(), g.user['id']),
                )
            conn.execute(
                'INSERT INTO cf_recipe_ingredients(recipe_ingredient_id,recipe_id,ingredient_id,quantity,unit,preparation_notes,is_optional,substitution_notes) VALUES(?,?,?,?,?,?,?,?)',
                (uid(), recipe_id, ingredient_id, item['quantity'], item['unit'].strip(), item['preparation_notes'].strip(),
                 int(item['optional']), item['substitution_notes'].strip()),
            )
        process_id = uid()
        conn.execute(
            'INSERT INTO cf_process_templates(process_template_id,recipe_id,name,created_by) VALUES(?,?,?,?)',
            (process_id, recipe_id, recipe['name'].strip()+' process v'+str(next_version), g.user['id']),
        )
        for index, step in enumerate(steps, start=1):
            step_id = uid()
            conn.execute(
                'INSERT INTO cf_process_steps(step_id,process_template_id,step_number,title,description,estimated_time_minutes,temperature_target_celsius,temperature_tolerance,humidity_target_percent,humidity_tolerance,ph_target,ph_tolerance) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (step_id, process_id, index, step['title'].strip(), step['description'].strip(),
                 step['estimated_time_minutes'], step['temperature_target_celsius'], step['temperature_tolerance'],
                 step['humidity_target_percent'], step['humidity_tolerance'], step['ph_target'], step['ph_tolerance']),
            )
            for substep_index, substep in enumerate(step['substeps'], start=1):
                conn.execute(
                    'INSERT INTO cf_substeps(substep_id,step_id,substep_number,description) VALUES(?,?,?,?)',
                    (uid(), step_id, substep_index, substep.strip()),
                )
        audit(conn, g.user['id'], 'creamery_recipe_template_created', recipe_id, 'creamery',
              {'template_key': key, 'version': next_version})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Recipe template conflicts with an existing cheese type or ingredient', 409)
    saved = conn.execute('SELECT * FROM cf_recipes WHERE recipe_id=?', (recipe_id,)).fetchone()
    return jsonify(serialize_recipe_template(conn, saved)), 201


@creamery_batches.get('/areas/creamery/batch-configuration')
@auth
def get_batch_configuration():
    if not allowed():
        return fail('Forbidden', 403)
    rows = db().execute('SELECT * FROM creamery_batch_configs ORDER BY version DESC').fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item['fields'] = json.loads(item['fields'])
        item['stages'] = json.loads(item['stages'])
        result.append(item)
    return jsonify(result)


@creamery_batches.post('/areas/creamery/batch-configuration')
@auth
def create_batch_configuration():
    if not allowed(manage=True):
        return fail('Forbidden', 403)
    data = body()
    if set(data) != {'base_version', 'fields', 'stages', 'change_note'}:
        return fail('Invalid batch configuration')
    values = config_values(data['fields'], data['stages'])
    base = data['base_version']
    if values is None or not isinstance(base, int) or isinstance(base, bool) or not text(data['change_note'], 2000):
        return fail('Invalid batch configuration')
    conn = db()
    conn.execute('BEGIN IMMEDIATE')
    try:
        previous = latest_config(conn)
        version = previous['version'] if previous else 0
        if version != base:
            conn.rollback()
            return fail('Batch configuration changed; refresh before saving', 409)
        ident = uid()
        conn.execute(
            'INSERT INTO creamery_batch_configs(id,version,fields,stages,change_note,created_by) VALUES(?,?,?,?,?,?)',
            (ident, version + 1, dump(values[0]), dump(values[1]), data['change_note'].strip(), g.user['id']),
        )
        audit(conn, g.user['id'], 'creamery_batch_configuration_created', ident, 'creamery',
              {'version': version + 1, 'change_note': data['change_note'].strip()})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Batch configuration changed; refresh before saving', 409)
    return jsonify({'id': ident, 'version': version + 1}), 201


@creamery_batches.get('/areas/creamery/batches')
@auth
def list_batches():
    if not allowed():
        return fail('Forbidden', 403)
    rows = db().execute(
        'SELECT b.id,b.batch_number,b.created_at,v.version,v.record_json,v.recorded_at,v.recipe_template_id,v.process_template_id,'
        'u.display_name AS recorded_by,r.name AS recipe_name,c.name AS cheese_type_name '
        'FROM creamery_batches b JOIN creamery_batch_versions v ON v.batch_id=b.id '
        'LEFT JOIN cf_recipes r ON r.recipe_id=v.recipe_template_id '
        'LEFT JOIN cf_cheese_types c ON c.cheese_type_id=r.cheese_type_id '
        'JOIN users u ON u.id=v.recorded_by '
        'WHERE v.version=(SELECT MAX(v2.version) FROM creamery_batch_versions v2 WHERE v2.batch_id=b.id) '
        'ORDER BY b.created_at DESC,b.id'
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item['record'] = json.loads(item.pop('record_json'))
        recipe = db().execute('SELECT * FROM cf_recipes WHERE recipe_id=?', (item['recipe_template_id'],)).fetchone() if item['recipe_template_id'] else None
        item['recipe_template'] = serialize_recipe_template(db(), recipe) if recipe else None
        review = db().execute(
            'SELECT * FROM creamery_batch_reviews WHERE batch_id=? ORDER BY created_at DESC,id DESC LIMIT 1',
            (row['id'],),
        ).fetchone()
        item['latest_review'] = dict(review) if review else None
        result.append(item)
    return jsonify(result)


@creamery_batches.get('/areas/creamery/batches/<batch_id>')
@auth
def get_batch(batch_id):
    if not allowed():
        return fail('Forbidden', 403)
    conn = db()
    batch = conn.execute('SELECT * FROM creamery_batches WHERE id=?', (batch_id,)).fetchone()
    if not batch:
        return fail('Batch not found', 404)
    versions = []
    for row in conn.execute(
        'SELECT v.*,u.display_name AS recorded_by_name,r.name AS recipe_name,c.name AS cheese_type_name FROM creamery_batch_versions v '
        'LEFT JOIN cf_recipes r ON r.recipe_id=v.recipe_template_id '
        'LEFT JOIN cf_cheese_types c ON c.cheese_type_id=r.cheese_type_id '
        'JOIN users u ON u.id=v.recorded_by WHERE v.batch_id=? ORDER BY v.version',
        (batch_id,),
    ):
        item = dict(row)
        item['record'] = json.loads(item.pop('record_json'))
        versions.append(item)
    links = [dict(row) for row in conn.execute(
        'SELECT l.*,u.display_name AS linked_by_name FROM creamery_batch_links l '
        'JOIN users u ON u.id=l.linked_by WHERE l.batch_id=? ORDER BY l.linked_at,l.id',
        (batch_id,),
    )]
    reviews = [dict(row) for row in conn.execute(
        'SELECT * FROM creamery_batch_reviews WHERE batch_id=? ORDER BY created_at,id', (batch_id,),
    )]
    return jsonify({'batch': dict(batch), 'versions': versions, 'links': links, 'reviews': reviews})


@creamery_batches.post('/areas/creamery/batches')
@auth
def create_batch():
    if not allowed(write=True):
        return fail('Forbidden', 403)
    data = body()
    recipe_template_id = data.pop('recipe_template_id', None)
    process_template_id = data.pop('process_template_id', None)
    conn = db()
    config = latest_config(conn)
    if recipe_template_id is not None:
        if not text(recipe_template_id, 100):
            return fail('Invalid recipe template')
        recipe = conn.execute('SELECT * FROM cf_recipes WHERE recipe_id=?', (recipe_template_id,)).fetchone()
        if not recipe or conn.execute(
            'SELECT 1 FROM cf_recipes WHERE template_key=? AND version>? LIMIT 1',
            (recipe['template_key'], recipe['version']),
        ).fetchone():
            return fail('Select the current recipe template version', 409)
        if data.get('product') != recipe['name']:
            return fail('Batch product must match the selected recipe template')
        if process_template_id is None:
            process = conn.execute(
                'SELECT process_template_id FROM cf_process_templates WHERE recipe_id=? ORDER BY created_at DESC LIMIT 1',
                (recipe_template_id,),
            ).fetchone()
            process_template_id = process['process_template_id'] if process else None
        if process_template_id and not conn.execute(
            'SELECT 1 FROM cf_process_templates WHERE process_template_id=? AND recipe_id=?',
            (process_template_id, recipe_template_id),
        ).fetchone():
            return fail('Process template does not belong to the selected recipe')
    elif process_template_id is not None:
        return fail('A process template requires its recipe template')
    if not validate_record(data, config, process_template_id):
        return fail('Invalid batch record or values not present in the current configuration')
    ident = uid()
    conn.execute('BEGIN IMMEDIATE')
    try:
        latest = latest_config(conn)
        if (latest['id'] if latest else None) != (config['id'] if config else None):
            conn.rollback()
            return fail('Batch configuration changed; refresh and retry', 409)
        conn.execute(
            'INSERT INTO creamery_batches(id,batch_number,created_by) VALUES(?,?,?)',
            (ident, data['batch_number'].strip(), g.user['id']),
        )
        conn.execute(
            'INSERT INTO creamery_batch_versions(id,batch_id,version,config_id,record_json,recorded_by,recipe_template_id,process_template_id) VALUES(?,?,?,?,?,?,?,?)',
            (uid(), ident, 1, config['id'] if config else None, dump(data), g.user['id'], recipe_template_id, process_template_id),
        )
        create_makesheet_link(conn, ident, data['makesheet_reference'], g.user['id'])
        audit(conn, g.user['id'], 'creamery_batch_created', ident, 'creamery',
              {'batch_number': data['batch_number'].strip(), 'version': 1})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Batch number already exists', 409)
    row = read_latest(conn, ident)
    return jsonify({'id': ident, 'version': 1, 'recorded_at': row['recorded_at']}), 201


@creamery_batches.post('/areas/creamery/batches/<batch_id>/versions')
@auth
def add_batch_version(batch_id):
    if not allowed(write=True):
        return fail('Forbidden', 403)
    data = body()
    if set(data) != {'base_version', 'record', 'correction_reason'} or not isinstance(data['base_version'], int) or isinstance(data['base_version'], bool) or not text(data['correction_reason'], 2000):
        return fail('Invalid batch revision')
    conn = db()
    config = latest_config(conn)
    existing_batch = conn.execute('SELECT 1 FROM creamery_batches WHERE id=?', (batch_id,)).fetchone()
    existing_version = read_latest(conn, batch_id) if existing_batch else None
    if not existing_batch or not existing_version:
        return fail('Batch not found', 404)
    if not validate_record(data['record'], config, existing_version['process_template_id']):
        return fail('Invalid batch record or values not present in the current configuration')
    conn.execute('BEGIN IMMEDIATE')
    try:
        batch = conn.execute('SELECT * FROM creamery_batches WHERE id=?', (batch_id,)).fetchone()
        current = read_latest(conn, batch_id)
        if not batch or not current:
            conn.rollback()
            return fail('Batch not found', 404)
        if current['version'] != data['base_version']:
            conn.rollback()
            return fail('Batch changed; refresh before saving', 409)
        if data['record']['batch_number'].strip() != batch['batch_number']:
            conn.rollback()
            return fail('Batch number is immutable', 409)
        latest = latest_config(conn)
        if (latest['id'] if latest else None) != (config['id'] if config else None):
            conn.rollback()
            return fail('Batch configuration changed; refresh and retry', 409)
        version = current['version'] + 1
        conn.execute(
            'INSERT INTO creamery_batch_versions(id,batch_id,version,config_id,record_json,recorded_by,recipe_template_id,process_template_id,correction_reason) VALUES(?,?,?,?,?,?,?,?,?)',
            (uid(), batch_id, version, config['id'] if config else None, dump(data['record']), g.user['id'],
             current['recipe_template_id'], current['process_template_id'], data['correction_reason'].strip()),
        )
        create_makesheet_link(conn, batch_id, data['record']['makesheet_reference'], g.user['id'])
        audit(conn, g.user['id'], 'creamery_batch_version_created', batch_id, 'creamery',
              {'version': version, 'correction_reason': data['correction_reason'].strip()})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Batch changed; refresh before saving', 409)
    row = read_latest(conn, batch_id)
    return jsonify({'id': batch_id, 'version': version, 'recorded_at': row['recorded_at']}), 201


@creamery_batches.post('/areas/creamery/batches/<batch_id>/reviews')
@auth
def review_batch(batch_id):
    if not allowed(manage=True):
        return fail('Forbidden', 403)
    data = body()
    if set(data) != {'outcome', 'comments'} or data['outcome'] not in ('reviewed', 'requires_follow_up') or not text(data['comments'], 4000):
        return fail('Manager review outcome and comments are required')
    conn = db()
    if not conn.execute('SELECT 1 FROM creamery_batches WHERE id=?', (batch_id,)).fetchone():
        return fail('Batch not found', 404)
    ident = uid()
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute(
            'INSERT INTO creamery_batch_reviews(id,batch_id,reviewer_id,reviewer_name,outcome,comments) VALUES(?,?,?,?,?,?)',
            (ident, batch_id, g.user['id'], g.user['display_name'], data['outcome'], data['comments'].strip()),
        )
        audit(conn, g.user['id'], 'creamery_batch_reviewed', batch_id, 'creamery', {'outcome': data['outcome']})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return jsonify({'id': ident}), 201


@creamery_batches.post('/areas/creamery/batches/<batch_id>/links')
@auth
def add_batch_link(batch_id):
    if not allowed(write=True):
        return fail('Forbidden', 403)
    data = body()
    if set(data) != {'link_type', 'reference', 'linked_record_id'}:
        return fail('Invalid batch link')
    link_type = data['link_type']
    reference = data['reference']
    linked_record_id = data['linked_record_id']
    if link_type not in ('makesheet', 'sfbb_record', 'inspection_record') or not text(reference, 500):
        return fail('Invalid batch link')
    if linked_record_id is not None and not text(linked_record_id, 200):
        return fail('Invalid linked record')
    if link_type == 'sfbb_record':
        if not linked_record_id or not (
            db().execute('SELECT 1 FROM records WHERE id=? AND area_id=?', (linked_record_id, 'creamery')).fetchone()
            or db().execute('SELECT 1 FROM operational_records WHERE id=? AND area_id=?', (linked_record_id, 'creamery')).fetchone()
        ):
            return fail('Creamery SFBB record not found', 404)
    if link_type == 'inspection_record' and linked_record_id:
        found = db().execute(
            'SELECT 1 FROM pdf_archives WHERE id=? AND area_id=?',
            (linked_record_id, 'creamery'),
        ).fetchone() or db().execute(
            "SELECT 1 FROM records WHERE id=? AND area_id=? AND activity='inspection'",
            (linked_record_id, 'creamery'),
        ).fetchone()
        if not found:
            return fail('Creamery inspection record not found', 404)
    if not db().execute('SELECT 1 FROM creamery_batches WHERE id=?', (batch_id,)).fetchone():
        return fail('Batch not found', 404)
    ident = uid()
    conn = db()
    conn.execute('BEGIN IMMEDIATE')
    try:
        if conn.execute(
            'SELECT 1 FROM creamery_batch_links WHERE batch_id=? AND link_type=? AND reference=?',
            (batch_id, link_type, reference.strip()),
        ).fetchone():
            conn.rollback()
            return fail('This link is already recorded', 409)
        conn.execute(
            'INSERT INTO creamery_batch_links(id,batch_id,link_type,reference,linked_record_id,linked_by) VALUES(?,?,?,?,?,?)',
            (ident, batch_id, link_type, reference.strip(), linked_record_id, g.user['id']),
        )
        audit(conn, g.user['id'], 'creamery_batch_linked', ident, 'creamery',
              {'batch_id': batch_id, 'link_type': link_type, 'reference': reference.strip()})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return fail('Batch link changed; refresh and retry', 409)
    return jsonify({'id': ident}), 201
