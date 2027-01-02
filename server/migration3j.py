"""Import CheeseForge recipe/process schema concepts into the existing hub DB.

Adapted from CheeseForge DB's MIT-licensed SQLite schema; the Food Safety Hub
users, batches, versions, authentication and audit tables remain authoritative.
"""


def upgrade(conn):
    batch_version_columns = {row[1] for row in conn.execute('PRAGMA table_info(creamery_batch_versions)')}
    if 'recipe_template_id' not in batch_version_columns:
        conn.execute('ALTER TABLE creamery_batch_versions ADD COLUMN recipe_template_id TEXT REFERENCES cf_recipes(recipe_id)')
    if 'process_template_id' not in batch_version_columns:
        conn.execute('ALTER TABLE creamery_batch_versions ADD COLUMN process_template_id TEXT REFERENCES cf_process_templates(process_template_id)')
    if 'correction_reason' not in batch_version_columns:
        conn.execute("ALTER TABLE creamery_batch_versions ADD COLUMN correction_reason TEXT NOT NULL DEFAULT ''")
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS cf_cheese_types (
            cheese_type_id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL DEFAULT '',
            milk_type TEXT NOT NULL,
            texture TEXT NOT NULL DEFAULT '',
            flavor_profile TEXT NOT NULL DEFAULT '',
            aging_time_min INTEGER,
            aging_time_max INTEGER,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            CHECK(aging_time_min IS NULL OR aging_time_min >= 0),
            CHECK(aging_time_max IS NULL OR aging_time_max >= aging_time_min)
        );
        CREATE TABLE IF NOT EXISTS cf_ingredients (
            ingredient_id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL DEFAULT '',
            units_of_measure TEXT NOT NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE TABLE IF NOT EXISTS cf_recipes (
            recipe_id TEXT PRIMARY KEY,
            template_key TEXT NOT NULL,
            cheese_type_id TEXT NOT NULL REFERENCES cf_cheese_types(cheese_type_id),
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            yield_amount REAL,
            yield_unit TEXT NOT NULL DEFAULT '',
            difficulty_level INTEGER,
            total_time_minutes INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            version INTEGER NOT NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            UNIQUE(template_key,version),
            CHECK(yield_amount IS NULL OR yield_amount >= 0),
            CHECK(difficulty_level IS NULL OR difficulty_level BETWEEN 1 AND 5),
            CHECK(total_time_minutes IS NULL OR total_time_minutes >= 0)
        );
        CREATE INDEX IF NOT EXISTS cf_recipes_latest
            ON cf_recipes(template_key,version DESC);
        CREATE TABLE IF NOT EXISTS cf_recipe_ingredients (
            recipe_ingredient_id TEXT PRIMARY KEY,
            recipe_id TEXT NOT NULL REFERENCES cf_recipes(recipe_id),
            ingredient_id TEXT NOT NULL REFERENCES cf_ingredients(ingredient_id),
            quantity REAL NOT NULL,
            unit TEXT NOT NULL,
            preparation_notes TEXT NOT NULL DEFAULT '',
            is_optional INTEGER NOT NULL DEFAULT 0 CHECK(is_optional IN (0,1)),
            substitution_notes TEXT NOT NULL DEFAULT '',
            CHECK(quantity > 0)
        );
        CREATE TABLE IF NOT EXISTS cf_process_templates (
            process_template_id TEXT PRIMARY KEY,
            recipe_id TEXT NOT NULL REFERENCES cf_recipes(recipe_id),
            name TEXT NOT NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE TABLE IF NOT EXISTS cf_process_steps (
            step_id TEXT PRIMARY KEY,
            process_template_id TEXT NOT NULL REFERENCES cf_process_templates(process_template_id),
            step_number INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            estimated_time_minutes INTEGER,
            temperature_target_celsius REAL,
            temperature_tolerance REAL,
            humidity_target_percent REAL,
            humidity_tolerance REAL,
            ph_target REAL,
            ph_tolerance REAL,
            UNIQUE(process_template_id,step_number),
            CHECK(estimated_time_minutes IS NULL OR estimated_time_minutes >= 0)
        );
        CREATE TABLE IF NOT EXISTS cf_substeps (
            substep_id TEXT PRIMARY KEY,
            step_id TEXT NOT NULL REFERENCES cf_process_steps(step_id),
            substep_number INTEGER NOT NULL,
            description TEXT NOT NULL,
            estimated_time_minutes INTEGER,
            UNIQUE(step_id,substep_number),
            CHECK(estimated_time_minutes IS NULL OR estimated_time_minutes >= 0)
        );
        CREATE TABLE IF NOT EXISTS creamery_batch_reviews (
            id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL REFERENCES creamery_batches(id),
            reviewer_id TEXT NOT NULL REFERENCES users(id),
            reviewer_name TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK(outcome IN ('reviewed','requires_follow_up')),
            comments TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE INDEX IF NOT EXISTS creamery_batch_reviews_latest
            ON creamery_batch_reviews(batch_id,created_at DESC,id);

        CREATE TRIGGER IF NOT EXISTS no_cf_cheese_types_update BEFORE UPDATE ON cf_cheese_types BEGIN SELECT RAISE(ABORT,'CheeseForge-derived types are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_cheese_types_delete BEFORE DELETE ON cf_cheese_types BEGIN SELECT RAISE(ABORT,'CheeseForge-derived types are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_ingredients_update BEFORE UPDATE ON cf_ingredients BEGIN SELECT RAISE(ABORT,'CheeseForge-derived ingredients are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_ingredients_delete BEFORE DELETE ON cf_ingredients BEGIN SELECT RAISE(ABORT,'CheeseForge-derived ingredients are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_recipes_update BEFORE UPDATE ON cf_recipes BEGIN SELECT RAISE(ABORT,'recipe template versions are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_recipes_delete BEFORE DELETE ON cf_recipes BEGIN SELECT RAISE(ABORT,'recipe template versions are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_recipe_ingredients_update BEFORE UPDATE ON cf_recipe_ingredients BEGIN SELECT RAISE(ABORT,'recipe ingredients are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_recipe_ingredients_delete BEFORE DELETE ON cf_recipe_ingredients BEGIN SELECT RAISE(ABORT,'recipe ingredients are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_process_templates_update BEFORE UPDATE ON cf_process_templates BEGIN SELECT RAISE(ABORT,'process templates are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_process_templates_delete BEFORE DELETE ON cf_process_templates BEGIN SELECT RAISE(ABORT,'process templates are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_process_steps_update BEFORE UPDATE ON cf_process_steps BEGIN SELECT RAISE(ABORT,'process steps are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_process_steps_delete BEFORE DELETE ON cf_process_steps BEGIN SELECT RAISE(ABORT,'process steps are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_substeps_update BEFORE UPDATE ON cf_substeps BEGIN SELECT RAISE(ABORT,'process substeps are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_cf_substeps_delete BEFORE DELETE ON cf_substeps BEGIN SELECT RAISE(ABORT,'process substeps are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_review_update BEFORE UPDATE ON creamery_batch_reviews BEGIN SELECT RAISE(ABORT,'batch reviews are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_review_delete BEFORE DELETE ON creamery_batch_reviews BEGIN SELECT RAISE(ABORT,'batch reviews are append-only'); END;
    ''')
