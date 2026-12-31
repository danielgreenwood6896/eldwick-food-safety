"""Additive schema upgrade; safe to re-run on existing private SQLite databases."""

def upgrade(conn):
    columns={
        'equipment':{
            'category':"TEXT NOT NULL DEFAULT 'Other'", 'details':"TEXT NOT NULL DEFAULT ''",
            'monitoring_frequency':"TEXT NOT NULL DEFAULT ''", 'assigned_user_id':'TEXT REFERENCES users(id)',
        },
        'scheduled_tasks':{
            'deadline': 'TEXT', 'category':"TEXT NOT NULL DEFAULT 'other'",
            'instructions':"TEXT NOT NULL DEFAULT ''", 'priority':"TEXT NOT NULL DEFAULT 'normal'",
            'mandatory':'INTEGER NOT NULL DEFAULT 1', 'sort_order':'INTEGER NOT NULL DEFAULT 0',
            'weekdays':"TEXT NOT NULL DEFAULT '[]'", 'anchor_date':'TEXT', 'interval_days':'INTEGER',
            'assigned_role':'TEXT', 'requires_temperature':'INTEGER NOT NULL DEFAULT 0',
            'requires_photo':'INTEGER NOT NULL DEFAULT 0', 'requires_note':'INTEGER NOT NULL DEFAULT 0',
            'min_c':'REAL', 'max_c':'REAL',
        },
    }
    for table,fields in columns.items():
        existing={row[1] for row in conn.execute(f'PRAGMA table_info({table})')}
        for name,definition in fields.items():
            if name not in existing: conn.execute(f'ALTER TABLE {table} ADD COLUMN {name} {definition}')
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS area_schedule (
            area_id TEXT PRIMARY KEY REFERENCES areas(id),
            closed_weekdays TEXT NOT NULL DEFAULT '[]'
        );
        CREATE TABLE IF NOT EXISTS area_holidays (
            area_id TEXT NOT NULL REFERENCES areas(id), day TEXT NOT NULL,
            PRIMARY KEY(area_id,day)
        );
        CREATE TABLE IF NOT EXISTS task_completions (
            id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES scheduled_tasks(id),
            area_id TEXT NOT NULL REFERENCES areas(id), scheduled_for TEXT NOT NULL,
            record_id TEXT NOT NULL UNIQUE REFERENCES records(id),
            UNIQUE(task_id,scheduled_for)
        );
        CREATE TRIGGER IF NOT EXISTS no_task_completion_update BEFORE UPDATE ON task_completions BEGIN SELECT RAISE(ABORT,'task completions are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_task_completion_delete BEFORE DELETE ON task_completions BEGIN SELECT RAISE(ABORT,'task completions are append-only'); END;
    ''')
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS notification_rules (
            area_id TEXT PRIMARY KEY REFERENCES areas(id), enabled INTEGER NOT NULL DEFAULT 1,
            morning_time TEXT NOT NULL DEFAULT '10:00', afternoon_time TEXT NOT NULL DEFAULT '15:00',
            extra_recipients TEXT NOT NULL DEFAULT '[]'
        );
        CREATE TABLE IF NOT EXISTS notification_outbox (
            id TEXT PRIMARY KEY, unique_key TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
            area_id TEXT REFERENCES areas(id), recipient_id TEXT NOT NULL REFERENCES users(id),
            recipient_email TEXT NOT NULL, trigger_at TEXT NOT NULL, created_at TEXT NOT NULL,
            payload TEXT NOT NULL, delivery_state TEXT NOT NULL DEFAULT 'captured'
        );
        CREATE TABLE IF NOT EXISTS notification_attempts (
            id TEXT PRIMARY KEY, notification_id TEXT NOT NULL REFERENCES notification_outbox(id),
            attempted_at TEXT NOT NULL, result TEXT NOT NULL, detail TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS daily_report_settings (
            id INTEGER PRIMARY KEY CHECK(id=1), report_time TEXT NOT NULL DEFAULT '18:00'
        );
        INSERT OR IGNORE INTO daily_report_settings(id,report_time) VALUES(1,'18:00');
        CREATE TABLE IF NOT EXISTS daily_report_snapshots (
            id TEXT PRIMARY KEY, report_day TEXT NOT NULL UNIQUE, generated_at TEXT NOT NULL, payload TEXT NOT NULL
        );
        CREATE TRIGGER IF NOT EXISTS no_daily_report_update BEFORE UPDATE ON daily_report_snapshots BEGIN SELECT RAISE(ABORT,'reports are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_daily_report_delete BEFORE DELETE ON daily_report_snapshots BEGIN SELECT RAISE(ABORT,'reports are append-only'); END;
    ''')
