"""Add V2-D operational records and period-based recurring task occurrences."""
from .core import now


def upgrade(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS operational_records (
            id TEXT PRIMARY KEY,
            area_id TEXT NOT NULL REFERENCES areas(id),
            record_type TEXT NOT NULL CHECK(record_type IN (
                'delivery','service_temperature','food_waste','probe_calibration','equipment_temperature'
            )),
            recorded_at TEXT NOT NULL,
            user_id TEXT NOT NULL REFERENCES users(id),
            display_name TEXT NOT NULL,
            passed INTEGER NOT NULL CHECK(passed IN (0,1)),
            corrective_action TEXT NOT NULL DEFAULT '',
            data TEXT NOT NULL,
            original_at TEXT,
            import_source_id TEXT
        );
        CREATE INDEX IF NOT EXISTS operational_records_area_type_time
            ON operational_records(area_id,record_type,recorded_at);
        CREATE TRIGGER IF NOT EXISTS no_operational_record_update
        BEFORE UPDATE ON operational_records BEGIN
            SELECT RAISE(ABORT,'operational records are append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_operational_record_delete
        BEFORE DELETE ON operational_records BEGIN
            SELECT RAISE(ABORT,'operational records are append-only');
        END;

        CREATE TABLE IF NOT EXISTS task_occurrences (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES scheduled_tasks(id),
            area_id TEXT NOT NULL REFERENCES areas(id),
            period_key TEXT NOT NULL,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('outstanding','completed','overdue')),
            record_id TEXT REFERENCES records(id),
            completed_at TEXT,
            overdue_at TEXT,
            late_completed INTEGER NOT NULL DEFAULT 0,
            UNIQUE(task_id,period_key)
        );
        CREATE INDEX IF NOT EXISTS task_occurrences_status
            ON task_occurrences(area_id,status,period_start);
        CREATE TRIGGER IF NOT EXISTS no_task_occurrence_delete
        BEFORE DELETE ON task_occurrences BEGIN
            SELECT RAISE(ABORT,'task occurrences are historical');
        END;

        CREATE TABLE IF NOT EXISTS closure_periods (
            id TEXT PRIMARY KEY,
            area_id TEXT NOT NULL REFERENCES areas(id),
            start_day TEXT NOT NULL,
            end_day TEXT NOT NULL,
            reason TEXT NOT NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
        );
        CREATE INDEX IF NOT EXISTS closure_periods_area_days
            ON closure_periods(area_id,start_day,end_day,active);
        CREATE TABLE IF NOT EXISTS closure_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            closure_id TEXT NOT NULL,
            area_id TEXT NOT NULL REFERENCES areas(id),
            action TEXT NOT NULL CHECK(action IN ('created','changed','removed','reopened')),
            actor_id TEXT NOT NULL REFERENCES users(id),
            actor_name TEXT NOT NULL,
            before_json TEXT,
            after_json TEXT,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TRIGGER IF NOT EXISTS no_closure_history_update
        BEFORE UPDATE ON closure_history BEGIN
            SELECT RAISE(ABORT,'closure history is append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS no_closure_history_delete
        BEFORE DELETE ON closure_history BEGIN
            SELECT RAISE(ABORT,'closure history is append-only');
        END;

        CREATE TABLE IF NOT EXISTS pdf_archives (
            id TEXT PRIMARY KEY,
            area_id TEXT NOT NULL REFERENCES areas(id),
            document_type TEXT NOT NULL,
            title TEXT NOT NULL,
            period_start TEXT,
            period_end TEXT,
            source_record_id TEXT,
            source_version TEXT,
            generated_at TEXT NOT NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            file_path TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            corrected_from TEXT REFERENCES pdf_archives(id)
        );
        CREATE INDEX IF NOT EXISTS pdf_archives_area_type
            ON pdf_archives(area_id,document_type,generated_at);
        CREATE TRIGGER IF NOT EXISTS no_pdf_archive_update
        BEFORE UPDATE ON pdf_archives BEGIN
            SELECT RAISE(ABORT,'PDF archives are immutable');
        END;
        CREATE TRIGGER IF NOT EXISTS no_pdf_archive_delete
        BEFORE DELETE ON pdf_archives BEGIN
            SELECT RAISE(ABORT,'PDF archives are immutable');
        END;
    ''')
