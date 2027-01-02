"""Add append-only Bistro FOH licensing records and configuration history."""


def upgrade(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS licensing_config_versions (
            id TEXT PRIMARY KEY,
            area_id TEXT NOT NULL REFERENCES areas(id),
            version INTEGER NOT NULL,
            payload TEXT NOT NULL,
            updated_by TEXT NOT NULL REFERENCES users(id),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            UNIQUE(area_id,version)
        );
        CREATE TABLE IF NOT EXISTS licensing_records (
            id TEXT PRIMARY KEY,
            area_id TEXT NOT NULL REFERENCES areas(id),
            record_type TEXT NOT NULL CHECK(record_type IN ('age_verification','licensing_incident')),
            reported_by TEXT NOT NULL REFERENCES users(id),
            employee_name TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE INDEX IF NOT EXISTS licensing_records_area_time
            ON licensing_records(area_id,occurred_at,id);
        CREATE TABLE IF NOT EXISTS licensing_record_events (
            id TEXT PRIMARY KEY,
            record_id TEXT NOT NULL REFERENCES licensing_records(id),
            actor_id TEXT NOT NULL REFERENCES users(id),
            actor_name TEXT NOT NULL,
            event_type TEXT NOT NULL CHECK(event_type IN ('correction','follow_up')),
            status TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE INDEX IF NOT EXISTS licensing_events_record_time
            ON licensing_record_events(record_id,created_at,id);
        CREATE TRIGGER IF NOT EXISTS no_licensing_config_update
        BEFORE UPDATE ON licensing_config_versions BEGIN
            SELECT RAISE(ABORT,'licensing configuration versions are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_licensing_config_delete
        BEFORE DELETE ON licensing_config_versions BEGIN
            SELECT RAISE(ABORT,'licensing configuration versions are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_licensing_record_update
        BEFORE UPDATE ON licensing_records BEGIN
            SELECT RAISE(ABORT,'licensing records are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_licensing_record_delete
        BEFORE DELETE ON licensing_records BEGIN
            SELECT RAISE(ABORT,'licensing records are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_licensing_event_update
        BEFORE UPDATE ON licensing_record_events BEGIN
            SELECT RAISE(ABORT,'licensing record events are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_licensing_event_delete
        BEFORE DELETE ON licensing_record_events BEGIN
            SELECT RAISE(ABORT,'licensing record events are append-only');
        END;
    ''')
