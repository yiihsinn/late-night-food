import sqlite3
from pathlib import Path

from app.config import get_settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    center_lat REAL NOT NULL,
    center_lng REAL NOT NULL,
    radius_meters INTEGER NOT NULL,
    place_type TEXT NOT NULL,
    time_mode TEXT NOT NULL,
    query_time TEXT,
    query_date TEXT,
    timezone TEXT,
    coverage_mode TEXT NOT NULL DEFAULT 'single_center',
    candidate_count INTEGER NOT NULL,
    raw_candidate_count INTEGER NOT NULL DEFAULT 0,
    deduped_candidate_count INTEGER NOT NULL DEFAULT 0,
    open_count INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_searches_created_at
ON searches(created_at);

CREATE TABLE IF NOT EXISTS place_details_cache (
    place_id TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_place_details_cache_expires_at
ON place_details_cache(expires_at);
"""


def get_connection(database_path: Path | None = None) -> sqlite3.Connection:
    db_path = database_path or get_settings().absolute_database_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database(database_path: Path | None = None) -> None:
    with get_connection(database_path) as connection:
        connection.executescript(SCHEMA_SQL)
        _ensure_search_columns(connection)
        connection.commit()


def _ensure_search_columns(connection: sqlite3.Connection) -> None:
    existing_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(searches)").fetchall()
    }
    migrations = {
        "coverage_mode": (
            "ALTER TABLE searches " "ADD COLUMN coverage_mode TEXT NOT NULL DEFAULT 'single_center'"
        ),
        "raw_candidate_count": (
            "ALTER TABLE searches ADD COLUMN raw_candidate_count INTEGER NOT NULL DEFAULT 0"
        ),
        "deduped_candidate_count": (
            "ALTER TABLE searches ADD COLUMN deduped_candidate_count INTEGER NOT NULL DEFAULT 0"
        ),
    }
    for column_name, statement in migrations.items():
        if column_name not in existing_columns:
            connection.execute(statement)
