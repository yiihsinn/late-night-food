import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.db.models import SearchLog
from app.db.sqlite import get_connection
from app.utils.logger import get_logger

logger = get_logger(__name__)


class CacheService:
    def __init__(self, database_path: Path | None = None, ttl_days: int | None = None) -> None:
        settings = get_settings()
        self.database_path = database_path or settings.absolute_database_path
        self.ttl_days = ttl_days if ttl_days is not None else settings.details_cache_ttl_days

    def get_place_details(self, place_id: str) -> dict[str, Any] | None:
        now = datetime.now(UTC).isoformat()
        try:
            with get_connection(self.database_path) as connection:
                row = connection.execute(
                    """
                    SELECT payload_json, expires_at
                    FROM place_details_cache
                    WHERE place_id = ?
                    """,
                    (place_id,),
                ).fetchone()
                if row is None:
                    return None
                if row["expires_at"] <= now:
                    connection.execute(
                        "DELETE FROM place_details_cache WHERE place_id = ?",
                        (place_id,),
                    )
                    connection.commit()
                    return None
                return json.loads(row["payload_json"])
        except (sqlite3.Error, json.JSONDecodeError) as exc:
            logger.warning("Failed to read cached details for %s: %s", place_id, exc)
            return None

    def set_place_details(self, place_id: str, payload: dict[str, Any]) -> None:
        fetched_at = datetime.now(UTC)
        expires_at = fetched_at + timedelta(days=self.ttl_days)
        try:
            with get_connection(self.database_path) as connection:
                connection.execute(
                    """
                    INSERT INTO place_details_cache(place_id, payload_json, fetched_at, expires_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(place_id) DO UPDATE SET
                        payload_json = excluded.payload_json,
                        fetched_at = excluded.fetched_at,
                        expires_at = excluded.expires_at
                    """,
                    (
                        place_id,
                        json.dumps(payload),
                        fetched_at.isoformat(),
                        expires_at.isoformat(),
                    ),
                )
                connection.commit()
        except sqlite3.Error as exc:
            logger.warning("Failed to write cached details for %s: %s", place_id, exc)

    def log_search(self, log: SearchLog) -> None:
        try:
            with get_connection(self.database_path) as connection:
                connection.execute(
                    """
                    INSERT INTO searches(
                        center_lat,
                        center_lng,
                        radius_meters,
                        place_type,
                        time_mode,
                        query_time,
                        query_date,
                        timezone,
                        coverage_mode,
                        candidate_count,
                        raw_candidate_count,
                        deduped_candidate_count,
                        open_count
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        log.center_lat,
                        log.center_lng,
                        log.radius_meters,
                        log.place_type,
                        log.time_mode,
                        log.query_time,
                        log.query_date,
                        log.timezone,
                        log.coverage_mode,
                        log.candidate_count,
                        log.raw_candidate_count,
                        log.deduped_candidate_count,
                        log.open_count,
                    ),
                )
                connection.commit()
        except sqlite3.Error as exc:
            logger.warning("Failed to log search: %s", exc)
