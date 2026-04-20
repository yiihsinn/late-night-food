from datetime import datetime

from app.services.opening_hours import evaluate_open_status


def test_custom_time_open_during_overnight_period() -> None:
    place = {
        "regularOpeningHours": {
            "periods": [
                {
                    "open": {"day": 1, "hour": 22, "minute": 0},
                    "close": {"day": 2, "hour": 2, "minute": 0},
                }
            ]
        }
    }

    status = evaluate_open_status(place, datetime(2026, 4, 21, 0, 30), "custom")

    assert status.is_open is True
    assert status.closing_time == "02:00"


def test_custom_time_closed_before_overnight_period() -> None:
    place = {
        "regularOpeningHours": {
            "periods": [
                {
                    "open": {"day": 1, "hour": 22, "minute": 0},
                    "close": {"day": 2, "hour": 2, "minute": 0},
                }
            ]
        }
    }

    status = evaluate_open_status(place, datetime(2026, 4, 20, 21, 30), "custom")

    assert status.is_open is False


def test_custom_time_uses_regular_hours_not_current_open_now() -> None:
    place = {
        "currentOpeningHours": {"openNow": False},
        "regularOpeningHours": {
            "periods": [
                {
                    "open": {"day": 1, "hour": 18, "minute": 0},
                    "close": {"day": 2, "hour": 1, "minute": 0},
                }
            ]
        },
    }

    status = evaluate_open_status(place, datetime(2026, 4, 20, 23, 30), "custom")

    assert status.is_open is True
    assert status.closing_time == "Tue 01:00"


def test_now_respects_current_open_now_false() -> None:
    place = {
        "currentOpeningHours": {
            "openNow": False,
            "periods": [
                {
                    "open": {"day": 1, "hour": 0, "minute": 0},
                    "close": {"day": 2, "hour": 0, "minute": 0},
                }
            ],
        }
    }

    status = evaluate_open_status(place, datetime(2026, 4, 20, 23, 30), "now")

    assert status.is_open is False
    assert status.source == "current"


def test_legacy_period_format_is_supported() -> None:
    place = {
        "opening_hours": {
            "periods": [
                {
                    "open": {"day": 5, "time": "1100"},
                    "close": {"day": 6, "time": "0300"},
                }
            ]
        }
    }

    status = evaluate_open_status(place, datetime(2026, 4, 25, 2, 15), "custom")

    assert status.is_open is True
    assert status.closing_time == "03:00"
