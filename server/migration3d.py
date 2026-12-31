"""Additive Job 3D incident schema. No existing operational row is changed."""

def upgrade(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS scheduler_runs (
            id TEXT PRIMARY KEY, scheduled_at TEXT NOT NULL, started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL, result TEXT NOT NULL, detail TEXT NOT NULL
        );
        CREATE TRIGGER IF NOT EXISTS no_scheduler_run_update BEFORE UPDATE ON scheduler_runs BEGIN SELECT RAISE(ABORT,'scheduler runs are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_scheduler_run_delete BEFORE DELETE ON scheduler_runs BEGIN SELECT RAISE(ABORT,'scheduler runs are append-only'); END;
        CREATE TABLE IF NOT EXISTS checklist_proposals (
            id TEXT PRIMARY KEY, area_id TEXT NOT NULL REFERENCES areas(id), kind TEXT NOT NULL,
            base_version INTEGER NOT NULL, questions TEXT NOT NULL, change_note TEXT NOT NULL,
            proposed_by TEXT NOT NULL REFERENCES users(id), proposed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS checklist_decisions (
            id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL UNIQUE REFERENCES checklist_proposals(id),
            decided_by TEXT NOT NULL REFERENCES users(id), decided_at TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('approved','rejected')),
            note TEXT NOT NULL, version_id TEXT REFERENCES checklist_versions(id)
        );
        CREATE TRIGGER IF NOT EXISTS no_proposal_update BEFORE UPDATE ON checklist_proposals BEGIN SELECT RAISE(ABORT,'proposals are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_proposal_delete BEFORE DELETE ON checklist_proposals BEGIN SELECT RAISE(ABORT,'proposals are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_decision_update BEFORE UPDATE ON checklist_decisions BEGIN SELECT RAISE(ABORT,'decisions are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_decision_delete BEFORE DELETE ON checklist_decisions BEGIN SELECT RAISE(ABORT,'decisions are append-only'); END;
        CREATE TABLE IF NOT EXISTS incidents (
            id TEXT PRIMARY KEY, area_id TEXT NOT NULL REFERENCES areas(id),
            reported_by TEXT NOT NULL REFERENCES users(id), reporter_name TEXT NOT NULL,
            reported_at TEXT NOT NULL, category TEXT NOT NULL, description TEXT NOT NULL,
            affected TEXT NOT NULL DEFAULT '', equipment_id TEXT REFERENCES equipment(id),
            corrective_action TEXT NOT NULL DEFAULT '', responsible_id TEXT REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS incident_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL REFERENCES incidents(id),
            area_id TEXT NOT NULL REFERENCES areas(id), actor_id TEXT NOT NULL REFERENCES users(id),
            actor_name TEXT NOT NULL, created_at TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('OPEN','UNDER INVESTIGATION','AWAITING ACTION','RESOLVED','CLOSED')),
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS incidents_area_time ON incidents(area_id, reported_at);
        CREATE INDEX IF NOT EXISTS incident_events_history ON incident_events(incident_id, id);
        CREATE TRIGGER IF NOT EXISTS no_incident_update BEFORE UPDATE ON incidents BEGIN SELECT RAISE(ABORT,'incidents are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_incident_delete BEFORE DELETE ON incidents BEGIN SELECT RAISE(ABORT,'incidents are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_incident_event_update BEFORE UPDATE ON incident_events BEGIN SELECT RAISE(ABORT,'incident events are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_incident_event_delete BEFORE DELETE ON incident_events BEGIN SELECT RAISE(ABORT,'incident events are append-only'); END;
    ''')
