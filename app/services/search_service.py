from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from math import atan2, cos, radians, sin, sqrt
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.db.models import SearchLog
from app.schemas import PlaceResult, SearchRequest, SearchResponse
from app.services.cache_service import CacheService
from app.services.opening_hours import evaluate_open_status
from app.services.places_api import GooglePlacesClient, PlacesApiError
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class SearchPoint:
    label: str
    lat: float
    lng: float
    radius_meters: int


class SearchService:
    def __init__(
        self,
        places_client: GooglePlacesClient | None = None,
        cache_service: CacheService | None = None,
    ) -> None:
        self.places_client = places_client or GooglePlacesClient()
        self.cache_service = cache_service or CacheService()

    async def search(self, request: SearchRequest) -> SearchResponse:
        searched_at = datetime.now(UTC)
        raw_candidates: list[dict[str, Any]] = []
        deduped_candidates: dict[str, dict[str, Any]] = {}
        for point in _build_search_points(request):
            point_candidates = await self.places_client.search_nearby(
                center_lat=point.lat,
                center_lng=point.lng,
                radius_meters=point.radius_meters,
                place_type=request.place_type,
            )
            raw_candidates.extend(point_candidates)
            for candidate in point_candidates:
                place_id = _place_id(candidate)
                if place_id and place_id not in deduped_candidates:
                    deduped_candidates[place_id] = candidate

        candidates = list(deduped_candidates.values())

        results: list[PlaceResult] = []
        for candidate in candidates:
            place_id = _place_id(candidate)
            if not place_id:
                continue

            try:
                details = self.cache_service.get_place_details(place_id)
                if details is None:
                    details = await self.places_client.get_place_details(place_id)
                    self.cache_service.set_place_details(place_id, details)
            except PlacesApiError as exc:
                logger.warning("Skipping %s after details lookup failed: %s", place_id, exc)
                continue

            place = _merge_place(candidate, details)
            if _business_status(place) not in (None, "OPERATIONAL"):
                continue

            lat_lng = _lat_lng(place)
            if lat_lng is None:
                continue

            query_datetime = _query_datetime_for_place(request, place)
            open_status = evaluate_open_status(place, query_datetime, request.time_mode)
            if not open_status.is_open:
                continue

            open_after_23, open_after_midnight = _late_night_flags(
                place,
                query_datetime,
                open_status.is_open,
            )
            lat, lng = lat_lng
            results.append(
                PlaceResult(
                    place_id=place_id,
                    name=_place_name(place) or "Unnamed place",
                    address=_address(place),
                    place_type=request.place_type,
                    closing_time=open_status.closing_time,
                    closing_time_iso=(
                        open_status.closing_datetime.isoformat()
                        if open_status.closing_datetime is not None
                        else None
                    ),
                    minutes_until_close=_minutes_until_close(
                        query_datetime,
                        open_status.closing_datetime,
                    ),
                    open_after_23=open_after_23,
                    open_after_midnight=open_after_midnight,
                    distance_meters=round(
                        _distance_meters(request.center_lat, request.center_lng, lat, lng)
                    ),
                    lat=lat,
                    lng=lng,
                    google_maps_uri=_google_maps_uri(place),
                    types=_types(place),
                )
            )

        results.sort(key=lambda item: item.distance_meters)
        response = SearchResponse(
            raw_candidate_count=len(raw_candidates),
            deduped_candidate_count=len(candidates),
            open_count=len(results),
            searched_at=searched_at.isoformat(),
            center_lat=request.center_lat,
            center_lng=request.center_lng,
            radius_meters=request.radius_meters,
            place_type=request.place_type,
            time_mode=request.time_mode,
            query_time=request.query_time,
            query_date=request.query_date,
            timezone=request.timezone,
            coverage_mode=request.coverage_mode,
            results=results,
        )
        self.cache_service.log_search(
            SearchLog(
                center_lat=request.center_lat,
                center_lng=request.center_lng,
                radius_meters=request.radius_meters,
                place_type=request.place_type,
                time_mode=request.time_mode,
                query_time=request.query_time,
                query_date=request.query_date.isoformat() if request.query_date else None,
                timezone=request.timezone,
                coverage_mode=response.coverage_mode,
                candidate_count=response.deduped_candidate_count,
                raw_candidate_count=response.raw_candidate_count,
                deduped_candidate_count=response.deduped_candidate_count,
                open_count=response.open_count,
            )
        )
        return response


def _build_search_points(request: SearchRequest) -> list[SearchPoint]:
    center = SearchPoint(
        label="center",
        lat=request.center_lat,
        lng=request.center_lng,
        radius_meters=request.radius_meters,
    )
    if request.coverage_mode == "single_center":
        return [center]

    offset_meters = request.radius_meters * 0.5
    point_radius = max(50, round(request.radius_meters - offset_meters))
    north = _offset_coordinate(request.center_lat, request.center_lng, north_meters=offset_meters)
    south = _offset_coordinate(request.center_lat, request.center_lng, north_meters=-offset_meters)
    east = _offset_coordinate(request.center_lat, request.center_lng, east_meters=offset_meters)
    west = _offset_coordinate(request.center_lat, request.center_lng, east_meters=-offset_meters)
    return [
        center,
        SearchPoint("north", north[0], north[1], point_radius),
        SearchPoint("south", south[0], south[1], point_radius),
        SearchPoint("east", east[0], east[1], point_radius),
        SearchPoint("west", west[0], west[1], point_radius),
    ]


def _offset_coordinate(
    lat: float,
    lng: float,
    north_meters: float = 0,
    east_meters: float = 0,
) -> tuple[float, float]:
    meters_per_degree_lat = 111_320
    lat_offset = north_meters / meters_per_degree_lat
    cosine = cos(radians(lat))
    lng_offset = 0 if abs(cosine) < 0.000001 else east_meters / (meters_per_degree_lat * cosine)
    return _clamp_lat(lat + lat_offset), _normalize_lng(lng + lng_offset)


def _clamp_lat(value: float) -> float:
    return max(-90, min(90, value))


def _normalize_lng(value: float) -> float:
    while value < -180:
        value += 360
    while value > 180:
        value -= 360
    return value


def _merge_place(candidate: dict[str, Any], details: dict[str, Any]) -> dict[str, Any]:
    merged = dict(candidate)
    merged.update(details)
    return merged


def _place_id(place: dict[str, Any]) -> str | None:
    value = place.get("id") or place.get("place_id")
    if isinstance(value, str) and value:
        return value.removeprefix("places/")
    resource_name = place.get("name")
    if isinstance(resource_name, str) and resource_name.startswith("places/"):
        return resource_name.removeprefix("places/")
    return None


def _business_status(place: dict[str, Any]) -> str | None:
    value = place.get("businessStatus") or place.get("business_status")
    return value if isinstance(value, str) else None


def _place_name(place: dict[str, Any]) -> str | None:
    display_name = place.get("displayName")
    if isinstance(display_name, dict):
        text = display_name.get("text")
        if isinstance(text, str):
            return text
    name = place.get("name")
    if isinstance(name, str) and not name.startswith("places/"):
        return name
    return None


def _address(place: dict[str, Any]) -> str | None:
    value = place.get("formattedAddress") or place.get("formatted_address") or place.get("vicinity")
    return value if isinstance(value, str) else None


def _types(place: dict[str, Any]) -> list[str]:
    values = place.get("types")
    if not isinstance(values, list):
        return []
    return [value for value in values if isinstance(value, str)]


def _lat_lng(place: dict[str, Any]) -> tuple[float, float] | None:
    location = place.get("location")
    if isinstance(location, dict):
        lat = location.get("latitude")
        lng = location.get("longitude")
        if isinstance(lat, int | float) and isinstance(lng, int | float):
            return float(lat), float(lng)

    geometry = place.get("geometry")
    if isinstance(geometry, dict) and isinstance(geometry.get("location"), dict):
        location = geometry["location"]
        lat = location.get("lat")
        lng = location.get("lng")
        if isinstance(lat, int | float) and isinstance(lng, int | float):
            return float(lat), float(lng)
    return None


def _google_maps_uri(place: dict[str, Any]) -> str | None:
    value = place.get("googleMapsUri") or place.get("url")
    return value if isinstance(value, str) else None


def _query_datetime_for_place(request: SearchRequest, place: dict[str, Any]) -> datetime:
    if request.time_mode == "now":
        offset = _utc_offset_minutes(place)
        if offset is not None:
            return datetime.now(UTC).astimezone(timezone(timedelta(minutes=offset)))
        return datetime.now(_request_timezone(request.timezone))

    query_date = request.query_date or _today_in_timezone(request.timezone)
    hour, minute = _parse_query_time(request.query_time)
    tz = _request_timezone(request.timezone)
    return datetime.combine(query_date, time(hour=hour, minute=minute), tzinfo=tz)


def _late_night_flags(
    place: dict[str, Any],
    query_datetime: datetime,
    is_open_at_query: bool,
) -> tuple[bool, bool]:
    base_date = query_datetime.date()
    if query_datetime.hour < 5:
        base_date -= timedelta(days=1)

    after_23_datetime = datetime.combine(
        base_date,
        time(hour=23),
        tzinfo=query_datetime.tzinfo,
    )
    midnight_datetime = datetime.combine(
        base_date + timedelta(days=1),
        time(hour=0),
        tzinfo=query_datetime.tzinfo,
    )
    open_after_23 = (
        is_open_at_query and query_datetime >= after_23_datetime
    ) or evaluate_open_status(place, after_23_datetime, "custom").is_open
    open_after_midnight = (
        is_open_at_query and query_datetime >= midnight_datetime
    ) or evaluate_open_status(place, midnight_datetime, "custom").is_open
    return open_after_23, open_after_midnight


def _minutes_until_close(
    query_datetime: datetime,
    closing_datetime: datetime | None,
) -> int | None:
    if closing_datetime is None:
        return None
    return max(0, round((closing_datetime - query_datetime).total_seconds() / 60))


def _today_in_timezone(timezone_name: str | None) -> date:
    return datetime.now(_request_timezone(timezone_name)).date()


def _request_timezone(timezone_name: str | None) -> timezone | ZoneInfo:
    if timezone_name:
        try:
            return ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            logger.warning("Unknown timezone %s; falling back to UTC", timezone_name)
    return UTC


def _utc_offset_minutes(place: dict[str, Any]) -> int | None:
    for key in ("utcOffsetMinutes", "utc_offset_minutes", "utc_offset"):
        value = place.get(key)
        if isinstance(value, int):
            return value
    return None


def _parse_query_time(query_time: str | None) -> tuple[int, int]:
    if query_time is None:
        raise ValueError("query_time is required for custom searches")
    hour, minute = query_time.split(":", maxsplit=1)
    return int(hour), int(minute)


def _distance_meters(origin_lat: float, origin_lng: float, lat: float, lng: float) -> float:
    earth_radius_meters = 6_371_000
    d_lat = radians(lat - origin_lat)
    d_lng = radians(lng - origin_lng)
    lat1 = radians(origin_lat)
    lat2 = radians(lat)
    a = sin(d_lat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(d_lng / 2) ** 2
    c = 2 * atan2(sqrt(a), sqrt(1 - a))
    return earth_radius_meters * c
