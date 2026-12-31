"""Additive approval metadata, without rewriting existing records or versions."""
def upgrade(conn):
    columns={
        'checklist_proposals':{'target_id':'TEXT','baseline':'TEXT','flow_version':'INTEGER NOT NULL DEFAULT 0'},
        'equipment':{'config_version_id':'TEXT'},
        'scheduled_tasks':{'config_version_id':'TEXT','safety_critical':'INTEGER NOT NULL DEFAULT 0'},
    }
    for table, fields in columns.items():
        present={r[1] for r in conn.execute('PRAGMA table_info('+table+')')}
        for name,definition in fields.items():
            if name not in present: conn.execute(f'ALTER TABLE {table} ADD COLUMN {name} {definition}')
    conn.executescript('''
    CREATE TABLE IF NOT EXISTS approval_grants (
      user_id TEXT NOT NULL REFERENCES users(id), area_id TEXT NOT NULL REFERENCES areas(id),
      granted_by TEXT NOT NULL REFERENCES users(id), granted_at TEXT NOT NULL,
      PRIMARY KEY(user_id,area_id)
    );
    CREATE TABLE IF NOT EXISTS proposal_submissions (
      proposal_id TEXT PRIMARY KEY REFERENCES checklist_proposals(id),
      submitted_by TEXT NOT NULL REFERENCES users(id), submitted_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS configuration_versions (
      id TEXT PRIMARY KEY, area_id TEXT NOT NULL REFERENCES areas(id), entity_type TEXT NOT NULL,
      entity_id TEXT NOT NULL, version INTEGER NOT NULL, before_json TEXT NOT NULL, after_json TEXT NOT NULL,
      proposal_id TEXT NOT NULL UNIQUE REFERENCES checklist_proposals(id), proposer_id TEXT NOT NULL REFERENCES users(id),
      proposed_at TEXT NOT NULL, approver_id TEXT NOT NULL REFERENCES users(id), approved_at TEXT NOT NULL,
      effective_at TEXT NOT NULL, reason TEXT NOT NULL, UNIQUE(area_id,entity_type,entity_id,version)
    );
    CREATE TRIGGER IF NOT EXISTS no_submission_update BEFORE UPDATE ON proposal_submissions BEGIN SELECT RAISE(ABORT,'submissions are append-only'); END;
    CREATE TRIGGER IF NOT EXISTS no_submission_delete BEFORE DELETE ON proposal_submissions BEGIN SELECT RAISE(ABORT,'submissions are append-only'); END;
    CREATE TRIGGER IF NOT EXISTS no_config_version_update BEFORE UPDATE ON configuration_versions BEGIN SELECT RAISE(ABORT,'configuration versions are append-only'); END;
    CREATE TRIGGER IF NOT EXISTS no_config_version_delete BEFORE DELETE ON configuration_versions BEGIN SELECT RAISE(ABORT,'configuration versions are append-only'); END;
    ''')
