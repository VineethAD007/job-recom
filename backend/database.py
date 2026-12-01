"""Database connection helpers and schema initialization (SQLite & Turso)."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from flask import current_app, has_app_context

_bound_app = None


def bind_app(app):
    """Bind the Flask app so database helpers work both inside and outside app context."""
    global _bound_app
    _bound_app = app


def _active_config():
    if has_app_context():
        return current_app.config
    if _bound_app is not None:
        return _bound_app.config
    raise RuntimeError("Database accessed before Flask app initialization.")


def get_db_connection():
    """Open a configured SQLite or Turso connection with foreign keys enabled."""
    cfg = _active_config()
    backend = cfg["DATABASE_BACKEND"]
    if backend == "sqlite":
        connection = sqlite3.connect(cfg["DATABASE"])
        connection.row_factory = sqlite3.Row
    elif backend == "turso":
        database_url = cfg["TURSO_DATABASE_URL"]
        auth_token = cfg["TURSO_AUTH_TOKEN"]
        if not database_url or not auth_token:
            raise RuntimeError(
                "TURSO_DATABASE_URL and TURSO_AUTH_TOKEN are required for the Turso backend."
            )
        try:
            import turso_serverless
        except ImportError as exc:
            raise RuntimeError(
                "Install turso-serverless to use the Turso database backend."
            ) from exc
        connection = turso_serverless.connect(database_url, auth_token=auth_token)
        connection.row_factory = turso_serverless.Row
    else:
        raise RuntimeError("DATABASE_BACKEND must be either 'sqlite' or 'turso'.")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def get_integrity_errors():
    """Return the tuple of IntegrityError classes for the active database backend."""
    if _active_config()["DATABASE_BACKEND"] == "turso":
        import turso_serverless

        return (sqlite3.IntegrityError, turso_serverless.IntegrityError)
    return (sqlite3.IntegrityError,)


def init_db():
    """Create application tables if they do not already exist."""
    cfg = _active_config()
    if cfg["DATABASE_BACKEND"] == "sqlite":
        database = Path(cfg["DATABASE"])
        database.parent.mkdir(parents=True, exist_ok=True)
    with closing(get_db_connection()) as db, db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS profiles (
                user_id INTEGER PRIMARY KEY,
                data TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS job_interactions (
                user_id INTEGER NOT NULL,
                job_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, job_id),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                CHECK(status IN ('saved', 'dismissed', 'applied'))
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                job_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                application_date TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, job_id),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                CHECK(status IN ('Interested', 'Applied', 'Assessment', 'Interview', 'Offered', 'Rejected'))
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS roadmap_preferences (
                user_id INTEGER PRIMARY KEY,
                job_ids TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS skill_learning_progress (
                user_id INTEGER NOT NULL,
                skill TEXT NOT NULL,
                status TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, skill),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                CHECK(status IN ('learning', 'completed'))
            )
            """
        )


def read_user_profile(user_id):
    """Fetch and parse a user's saved JSON profile, returning {} if absent or invalid."""
    with closing(get_db_connection()) as db:
        row = db.execute(
            "SELECT data FROM profiles WHERE user_id = ?", (user_id,)
        ).fetchone()
    if row is None:
        return {}
    try:
        profile = json.loads(row["data"])
    except (json.JSONDecodeError, TypeError):
        return {}
    return profile if isinstance(profile, dict) else {}
