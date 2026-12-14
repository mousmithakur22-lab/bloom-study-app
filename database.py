"""SQLite connection management and forward-compatible schema setup."""

import sqlite3
from pathlib import Path

from flask import current_app, g


def get_db():
    """Return one SQLite connection for the current request."""
    if "db" not in g:
        database_path = Path(current_app.config["DATABASE"])
        database_path.parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(database_path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 5000")
    return g.db


def close_db(_error=None):
    """Close the request's database connection, if one was opened."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _add_missing_columns(db, table, definitions):
    existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
    for name, definition in definitions.items():
        if name not in existing:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def init_db(app):
    """Create current tables and migrate earlier BLOOM SQLite databases."""
    app.teardown_appcontext(close_db)

    with app.app_context():
        db = get_db()
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                subject TEXT NOT NULL,
                semester TEXT NOT NULL DEFAULT '',
                unit TEXT NOT NULL DEFAULT '',
                original_filename TEXT NOT NULL,
                storage_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS bookmarks (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, note_id)
            );
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                due_date TEXT NOT NULL DEFAULT '',
                is_complete INTEGER NOT NULL DEFAULT 0 CHECK (is_complete IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                due_date TEXT NOT NULL DEFAULT '',
                is_complete INTEGER NOT NULL DEFAULT 0 CHECK (is_complete IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS skills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                level INTEGER NOT NULL DEFAULT 1 CHECK (level BETWEEN 1 AND 5),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (owner_id, name COLLATE NOCASE)
            );
            CREATE TABLE IF NOT EXISTS study_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT '',
                session_date TEXT NOT NULL,
                start_time TEXT NOT NULL DEFAULT '',
                duration_minutes INTEGER NOT NULL DEFAULT 30 CHECK (duration_minutes BETWEEN 5 AND 480),
                is_complete INTEGER NOT NULL DEFAULT 0 CHECK (is_complete IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS coach_plan_drafts (
                id TEXT PRIMARY KEY,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                sessions_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                saved INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS project_members (
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'member')),
                invited_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (project_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS password_resets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                used_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS learning_goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                target_date TEXT NOT NULL DEFAULT '',
                progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                remind_at TEXT NOT NULL,
                channel TEXT NOT NULL DEFAULT 'in_app' CHECK (channel IN ('in_app', 'email')),
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'canceled')),
                sent_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS note_access (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                accessed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                access_count INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (user_id, note_id)
            );
            """
        )

        # These additions preserve databases created by earlier project steps.
        _add_missing_columns(db, "projects", {
            "updated_at": "TEXT NOT NULL DEFAULT ''",
        })
        _add_missing_columns(db, "tasks", {
            "project_id": "INTEGER REFERENCES projects(id) ON DELETE CASCADE",
            "assigned_to": "INTEGER REFERENCES users(id) ON DELETE SET NULL",
            "due_at": "TEXT NOT NULL DEFAULT ''",
            "priority": "TEXT NOT NULL DEFAULT 'medium'",
            "status": "TEXT NOT NULL DEFAULT 'pending'",
            "estimated_minutes": "INTEGER NOT NULL DEFAULT 30",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
        })
        _add_missing_columns(db, "study_sessions", {
            "start_time": "TEXT NOT NULL DEFAULT ''",
            "task_id": "INTEGER REFERENCES tasks(id) ON DELETE SET NULL",
            "chunk_number": "INTEGER NOT NULL DEFAULT 1",
        })
        db.execute(
            """INSERT OR IGNORE INTO project_members
               (project_id, user_id, role, invited_by, created_at)
               SELECT id, owner_id, 'owner', owner_id, created_at FROM projects"""
        )
        db.execute(
            "UPDATE tasks SET status = CASE WHEN is_complete = 1 THEN 'completed' ELSE 'pending' END "
            "WHERE status = 'pending' AND is_complete = 1"
        )
        db.execute("UPDATE tasks SET updated_at = created_at WHERE updated_at = ''")
        db.execute("UPDATE projects SET updated_at = created_at WHERE updated_at = ''")
        db.execute("UPDATE tasks SET due_at = due_date || 'T23:59' WHERE due_at = '' AND due_date != ''")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_owner_due ON tasks(owner_id, due_at, status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id, due_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_project_members_user ON project_members(user_id, project_id)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status, remind_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_goals_owner ON learning_goals(owner_id, target_date)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_note_access_recent ON note_access(user_id, accessed_at DESC)")
        db.execute(
            "INSERT INTO app_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            ("schema_version", "2"),
        )
        db.commit()
