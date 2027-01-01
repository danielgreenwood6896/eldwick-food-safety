"""Add immutable accountability reviews and explicit overall-review grants."""


def upgrade(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS overall_review_authorizations (
            officer_name TEXT PRIMARY KEY CHECK(officer_name IN ('Daniel','Laura')),
            user_id TEXT NOT NULL UNIQUE REFERENCES users(id),
            authorized_by TEXT NOT NULL REFERENCES users(id),
            authorized_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS overall_review_authorization_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            officer_name TEXT NOT NULL CHECK(officer_name IN ('Daniel','Laura')),
            user_id TEXT NOT NULL REFERENCES users(id),
            action TEXT NOT NULL CHECK(action IN ('authorized','revoked')),
            actor_id TEXT NOT NULL REFERENCES users(id),
            actor_name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS review_action_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_id TEXT NOT NULL,
            area_id TEXT REFERENCES areas(id),
            description TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('open','completed')),
            actor_id TEXT NOT NULL REFERENCES users(id),
            actor_name TEXT NOT NULL,
            source_type TEXT NOT NULL CHECK(source_type IN ('weekly','four_weekly')),
            source_review_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS weekly_reviews (
            id TEXT PRIMARY KEY,
            area_id TEXT NOT NULL REFERENCES areas(id),
            week_start TEXT NOT NULL,
            week_end TEXT NOT NULL,
            reviewer_id TEXT NOT NULL REFERENCES users(id),
            reviewer_name TEXT NOT NULL,
            submitted_at TEXT NOT NULL,
            comments TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('reviewed','reviewed_with_outstanding')),
            summary_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS four_weekly_reviews (
            id TEXT PRIMARY KEY,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            reviewer_id TEXT NOT NULL REFERENCES users(id),
            reviewer_name TEXT NOT NULL,
            officer_name TEXT NOT NULL CHECK(officer_name IN ('Daniel','Laura')),
            submitted_at TEXT NOT NULL,
            comments TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('reviewed','reviewed_with_outstanding')),
            summary_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS weekly_reviews_period ON weekly_reviews(area_id,week_start,submitted_at);
        CREATE INDEX IF NOT EXISTS four_weekly_reviews_period ON four_weekly_reviews(period_start,submitted_at);
        CREATE INDEX IF NOT EXISTS review_action_history ON review_action_events(action_id,id);
        CREATE TRIGGER IF NOT EXISTS no_overall_authorization_history_update BEFORE UPDATE ON overall_review_authorization_history BEGIN SELECT RAISE(ABORT,'authorization history is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_overall_authorization_history_delete BEFORE DELETE ON overall_review_authorization_history BEGIN SELECT RAISE(ABORT,'authorization history is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_review_action_event_update BEFORE UPDATE ON review_action_events BEGIN SELECT RAISE(ABORT,'review actions are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_review_action_event_delete BEFORE DELETE ON review_action_events BEGIN SELECT RAISE(ABORT,'review actions are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_weekly_review_update BEFORE UPDATE ON weekly_reviews BEGIN SELECT RAISE(ABORT,'weekly reviews are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_weekly_review_delete BEFORE DELETE ON weekly_reviews BEGIN SELECT RAISE(ABORT,'weekly reviews are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_four_weekly_review_update BEFORE UPDATE ON four_weekly_reviews BEGIN SELECT RAISE(ABORT,'four-weekly reviews are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS no_four_weekly_review_delete BEFORE DELETE ON four_weekly_reviews BEGIN SELECT RAISE(ABORT,'four-weekly reviews are append-only'); END;
    ''')
