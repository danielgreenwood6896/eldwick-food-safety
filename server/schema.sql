PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS areas (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, display_name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','manager','staff','eho')),
 password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 expires_at TEXT, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS user_areas (user_id TEXT NOT NULL REFERENCES users(id), area_id TEXT NOT NULL REFERENCES areas(id), PRIMARY KEY(user_id,area_id));
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resets (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires_at TEXT NOT NULL, used_at TEXT);
CREATE TABLE IF NOT EXISTS login_attempts (key TEXT PRIMARY KEY, count INTEGER NOT NULL, first_at TEXT NOT NULL, blocked_until TEXT);
CREATE TABLE IF NOT EXISTS equipment (id TEXT PRIMARY KEY, area_id TEXT NOT NULL REFERENCES areas(id), name TEXT NOT NULL, min_c REAL, max_c REAL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS suppliers (id TEXT PRIMARY KEY, area_id TEXT NOT NULL REFERENCES areas(id), name TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS scheduled_tasks (id TEXT PRIMARY KEY, area_id TEXT NOT NULL REFERENCES areas(id), title TEXT NOT NULL, recurrence TEXT NOT NULL, assigned_user_id TEXT REFERENCES users(id), active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS checklist_versions (
 id TEXT PRIMARY KEY, area_id TEXT NOT NULL REFERENCES areas(id), kind TEXT NOT NULL CHECK(kind IN ('opening','closing')),
 version INTEGER NOT NULL, questions TEXT NOT NULL, change_note TEXT NOT NULL, created_by TEXT NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), UNIQUE(area_id,kind,version)
);
CREATE TABLE IF NOT EXISTS records (
 id TEXT PRIMARY KEY, area_id TEXT NOT NULL REFERENCES areas(id), activity TEXT NOT NULL,
 user_id TEXT NOT NULL REFERENCES users(id), display_name TEXT NOT NULL,
 submitted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 passed INTEGER NOT NULL CHECK(passed IN (0,1)), corrective_action TEXT NOT NULL DEFAULT '',
 equipment_id TEXT REFERENCES equipment(id), checklist_version_id TEXT REFERENCES checklist_versions(id),
 data TEXT NOT NULL, original_at TEXT, import_source_id TEXT UNIQUE, author_status TEXT NOT NULL DEFAULT 'authenticated'
);
CREATE TABLE IF NOT EXISTS corrections (
 id TEXT PRIMARY KEY, record_id TEXT NOT NULL REFERENCES records(id), area_id TEXT NOT NULL REFERENCES areas(id),
 user_id TEXT NOT NULL REFERENCES users(id), reason TEXT NOT NULL, correction TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT REFERENCES users(id), area_id TEXT REFERENCES areas(id),
 event TEXT NOT NULL, entity_id TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}',
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TRIGGER IF NOT EXISTS no_record_update BEFORE UPDATE ON records BEGIN SELECT RAISE(ABORT,'records are append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_record_delete BEFORE DELETE ON records BEGIN SELECT RAISE(ABORT,'records are append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_correction_update BEFORE UPDATE ON corrections BEGIN SELECT RAISE(ABORT,'corrections are append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_correction_delete BEFORE DELETE ON corrections BEGIN SELECT RAISE(ABORT,'corrections are append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_checklist_update BEFORE UPDATE ON checklist_versions BEGIN SELECT RAISE(ABORT,'versions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_checklist_delete BEFORE DELETE ON checklist_versions BEGIN SELECT RAISE(ABORT,'versions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_audit_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_audit_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT,'audit is append-only'); END;
