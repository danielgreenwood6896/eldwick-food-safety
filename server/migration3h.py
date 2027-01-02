"""Add immutable Creamery batch history and Bistro BOH temperature-row mapping."""


def upgrade(conn):
    columns = {row[1] for row in conn.execute('PRAGMA table_info(records)')}
    for column in ('reading_day', 'reading_period', 'temperature_slot_id'):
        if column not in columns:
            conn.execute(f'ALTER TABLE records ADD COLUMN {column} TEXT')
    if 'submission_id' not in columns:
        conn.execute('ALTER TABLE records ADD COLUMN submission_id TEXT')
    conn.executescript('''
        CREATE UNIQUE INDEX IF NOT EXISTS records_unique_boh_temperature_slot
            ON records(area_id,temperature_slot_id,reading_day,reading_period)
            WHERE temperature_slot_id IS NOT NULL
              AND reading_day IS NOT NULL
              AND reading_period IS NOT NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS records_unique_submission_id
            ON records(submission_id)
            WHERE submission_id IS NOT NULL;

        CREATE TABLE IF NOT EXISTS bistro_boh_temperature_slots (
            slot_id TEXT PRIMARY KEY,
            slot_type TEXT NOT NULL CHECK(slot_type IN ('fridge','freezer')),
            label TEXT NOT NULL,
            equipment_id TEXT REFERENCES equipment(id),
            confirmed INTEGER NOT NULL DEFAULT 0 CHECK(confirmed IN (0,1)),
            changed_by TEXT REFERENCES users(id),
            changed_at TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS bistro_boh_temperature_equipment_unique
            ON bistro_boh_temperature_slots(equipment_id)
            WHERE equipment_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS creamery_batch_configs (
            id TEXT PRIMARY KEY,
            version INTEGER NOT NULL UNIQUE,
            fields TEXT NOT NULL,
            stages TEXT NOT NULL,
            change_note TEXT NOT NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE TABLE IF NOT EXISTS creamery_batches (
            id TEXT PRIMARY KEY,
            batch_number TEXT NOT NULL UNIQUE,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE TABLE IF NOT EXISTS creamery_batch_versions (
            id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL REFERENCES creamery_batches(id),
            version INTEGER NOT NULL,
            config_id TEXT REFERENCES creamery_batch_configs(id),
            record_json TEXT NOT NULL,
            recorded_by TEXT NOT NULL REFERENCES users(id),
            recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            UNIQUE(batch_id,version)
        );
        CREATE INDEX IF NOT EXISTS creamery_batch_versions_latest
            ON creamery_batch_versions(batch_id,version DESC);
        CREATE TABLE IF NOT EXISTS creamery_batch_links (
            id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL REFERENCES creamery_batches(id),
            link_type TEXT NOT NULL CHECK(link_type IN ('makesheet','sfbb_record','inspection_record')),
            reference TEXT NOT NULL,
            linked_record_id TEXT,
            linked_by TEXT NOT NULL REFERENCES users(id),
            linked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE INDEX IF NOT EXISTS creamery_batch_links_batch
            ON creamery_batch_links(batch_id,linked_at,id);

        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_config_update
        BEFORE UPDATE ON creamery_batch_configs BEGIN
            SELECT RAISE(ABORT,'Creamery batch configurations are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_config_delete
        BEFORE DELETE ON creamery_batch_configs BEGIN
            SELECT RAISE(ABORT,'Creamery batch configurations are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_update
        BEFORE UPDATE ON creamery_batches BEGIN
            SELECT RAISE(ABORT,'Creamery batches are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_delete
        BEFORE DELETE ON creamery_batches BEGIN
            SELECT RAISE(ABORT,'Creamery batches are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_version_update
        BEFORE UPDATE ON creamery_batch_versions BEGIN
            SELECT RAISE(ABORT,'Creamery batch versions are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_version_delete
        BEFORE DELETE ON creamery_batch_versions BEGIN
            SELECT RAISE(ABORT,'Creamery batch versions are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_link_update
        BEFORE UPDATE ON creamery_batch_links BEGIN
            SELECT RAISE(ABORT,'Creamery batch links are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_creamery_batch_link_delete
        BEFORE DELETE ON creamery_batch_links BEGIN
            SELECT RAISE(ABORT,'Creamery batch links are append-only');
        END;
    ''')
    conn.execute(
        "DELETE FROM bistro_boh_temperature_slots "
        "WHERE slot_id='fridge-4' AND equipment_id IS NULL"
    )
    for slot_id, slot_type, label in (
        ('fridge-1', 'fridge', 'Provisional Meat Fridge row - confirm equipment'),
        ('fridge-2', 'fridge', 'Provisional Veg Fridge row - confirm equipment'),
        ('fridge-3', 'fridge', 'Provisional Cheese Fridge row - confirm equipment'),
        ('freezer-1', 'freezer', 'Provisional Freezer 1 row - confirm equipment'),
        ('freezer-2', 'freezer', 'Provisional Freezer 2 row - confirm equipment'),
    ):
        conn.execute(
            'INSERT OR IGNORE INTO bistro_boh_temperature_slots(slot_id,slot_type,label) VALUES(?,?,?)',
            (slot_id, slot_type, label),
        )
