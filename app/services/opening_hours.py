from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

MINUTES_PER_DAY = 24 * 60
MINUTES_PER_WEEK = 7 * MINUTES_PER_DAY


@dataclass(frozen=True)
class OpenStatus:
    is_open: bool
    source: str
    closing_time: str | None = None
    closing_datetime: datetime | None = None
    reason: str | None = None


@dataclass(frozen=True)
class PeriodPoint:
    day: int
    hour: int
    minute: int

    @property
    def week_minute(self) -> int:
        return self.day * MINUTES_PER_DAY + self.hour * 60 + self.minute


@dataclass(frozen=True)
class OpeningPeriod:
    open: PeriodPoint
    close: PeriodPoint | None


def evaluate_open_status(
    place: dict[str, Any],
    query_datetime: datetime,
    time_mode: str,
) -> OpenStatus:
    hours = _select_hours(place, time_mode)
    if not hours:
        return OpenStatus(False, source="unknown", reason="opening hours unavailable")

    open_now = _extract_open_now(hours)
    if time_mode == "now" and open_now is False:
        return OpenStatus(False, source="current", reason="Google reports closed now")

    periods = _extract_periods(hours)
    if periods:
        computed = _evaluate_periods(periods, query_datetime, source=_source_name(time_mode))
        if time_mode == "now" and open_now is True and not computed.is_open:
            return OpenStatus(True, source="current", reason="Google reports open now")
        return computed

    if time_mode == "now" and open_now is True:
        return OpenStatus(True, source="current", reason="Google reports open now")

    return OpenStatus(False, source=_source_name(time_mode), reason="no usable periods")


def _select_hours(place: dict[str, Any], time_mode: str) -> dict[str, Any] | None:
    if time_mode == "now":
        return (
            _dict_or_none(place.get("currentOpeningHours"))
            or _dict_or_none(place.get("current_opening_hours"))
            or _dict_or_none(place.get("regularOpeningHours"))
            or _dict_or_none(place.get("opening_hours"))
        )
    return _dict_or_none(place.get("regularOpeningHours")) or _dict_or_none(
        place.get("opening_hours")
    )


def _dict_or_none(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _source_name(time_mode: str) -> str:
    return "current" if time_mode == "now" else "regular"


def _extract_open_now(hours: dict[str, Any]) -> bool | None:
    if isinstance(hours.get("openNow"), bool):
        return hours["openNow"]
    if isinstance(hours.get("open_now"), bool):
        return hours["open_now"]
    return None


def _extract_periods(hours: dict[str, Any]) -> list[OpeningPeriod]:
    raw_periods = hours.get("periods")
    if not isinstance(raw_periods, list):
        return []

    periods: list[OpeningPeriod] = []
    for raw_period in raw_periods:
        if not isinstance(raw_period, dict):
            continue
        open_point = _parse_period_point(raw_period.get("open"))
        if open_point is None:
            continue
        close_point = _parse_period_point(raw_period.get("close"))
        periods.append(OpeningPeriod(open=open_point, close=close_point))
    return periods


def _parse_period_point(value: Any) -> PeriodPoint | None:
    if not isinstance(value, dict):
        return None

    day = value.get("day")
    if not isinstance(day, int) or day < 0 or day > 6:
        return None

    if isinstance(value.get("time"), str):
        time_value = value["time"]
        if len(time_value) != 4 or not time_value.isdigit():
            return None
        hour = int(time_value[:2])
        minute = int(time_value[2:])
    else:
        hour = value.get("hour", 0)
        minute = value.get("minute", 0)
        if not isinstance(hour, int) or not isinstance(minute, int):
            return None

    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        return None
    return PeriodPoint(day=day, hour=hour, minute=minute)


def _evaluate_periods(
    periods: list[OpeningPeriod],
    query_datetime: datetime,
    source: str,
) -> OpenStatus:
    query_week_minute = _google_weekday(query_datetime) * MINUTES_PER_DAY
    query_week_minute += query_datetime.hour * 60 + query_datetime.minute

    for period in periods:
        if period.close is None:
            return OpenStatus(True, source=source, reason="open period has no close time")

        open_minute = period.open.week_minute
        close_minute = period.close.week_minute
        if close_minute <= open_minute:
            close_minute += MINUTES_PER_WEEK

        for adjusted_query in (query_week_minute, query_week_minute + MINUTES_PER_WEEK):
            if open_minute <= adjusted_query < close_minute:
                minutes_until_close = close_minute - adjusted_query
                closing_datetime = query_datetime + timedelta(minutes=minutes_until_close)
                return OpenStatus(
                    True,
                    source=source,
                    closing_time=_format_closing_time(query_datetime, closing_datetime),
                    closing_datetime=closing_datetime,
                )

    return OpenStatus(False, source=source, reason="outside opening periods")


def _google_weekday(value: datetime) -> int:
    # Google uses 0 for Sunday. Python datetime.weekday() uses 0 for Monday.
    return (value.weekday() + 1) % 7


def _format_closing_time(query_datetime: datetime, closing_datetime: datetime) -> str:
    if closing_datetime.date() == query_datetime.date():
        return closing_datetime.strftime("%H:%M")
    return closing_datetime.strftime("%a %H:%M")
