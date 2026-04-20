from dataclasses import dataclass


@dataclass(frozen=True)
class CachedPlaceDetails:
    place_id: str
    payload_json: str
    fetched_at: str
    expires_at: str


@dataclass(frozen=True)
class SearchLog:
    center_lat: float
    center_lng: float
    radius_meters: int
    place_type: str
    time_mode: str
    query_time: str | None
    query_date: str | None
    timezone: str | None
    coverage_mode: str
    candidate_count: int
    raw_candidate_count: int
    deduped_candidate_count: int
    open_count: int
