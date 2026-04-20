import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.db.sqlite import initialize_database
from app.schemas import SearchRequest
from app.services.cache_service import CacheService
from app.services.search_service import SearchService


class FakePlacesClient:
    def __init__(self) -> None:
        self.detail_calls: list[str] = []

    async def search_nearby(
        self,
        center_lat: float,
        center_lng: float,
        radius_meters: int,
        place_type: str,
    ) -> list[dict[str, Any]]:
        return [
            {"id": "open-place", "displayName": {"text": "Open Ramen"}},
            {"id": "closed-place", "displayName": {"text": "Closed Cafe"}},
        ]

    async def get_place_details(self, place_id: str) -> dict[str, Any]:
        self.detail_calls.append(place_id)
        details = {
            "open-place": {
                "id": "open-place",
                "displayName": {"text": "Open Ramen"},
                "formattedAddress": "1 Night Market Lane",
                "location": {"latitude": 0.001, "longitude": 0.001},
                "businessStatus": "OPERATIONAL",
                "types": ["ramen_restaurant", "restaurant"],
                "regularOpeningHours": {
                    "periods": [
                        {
                            "open": {"day": 1, "hour": 22, "minute": 0},
                            "close": {"day": 2, "hour": 2, "minute": 0},
                        }
                    ]
                },
            },
            "closed-place": {
                "id": "closed-place",
                "displayName": {"text": "Closed Cafe"},
                "formattedAddress": "2 Morning Street",
                "location": {"latitude": 0.002, "longitude": 0.002},
                "businessStatus": "OPERATIONAL",
                "types": ["cafe"],
                "regularOpeningHours": {
                    "periods": [
                        {
                            "open": {"day": 1, "hour": 8, "minute": 0},
                            "close": {"day": 1, "hour": 15, "minute": 0},
                        }
                    ]
                },
            },
        }
        return details[place_id]


class FivePointPlacesClient:
    def __init__(self) -> None:
        self.search_calls: list[tuple[float, float, int]] = []
        self.detail_calls: list[str] = []

    async def search_nearby(
        self,
        center_lat: float,
        center_lng: float,
        radius_meters: int,
        place_type: str,
    ) -> list[dict[str, Any]]:
        self.search_calls.append((center_lat, center_lng, radius_meters))
        responses = [
            [{"id": "dupe-place"}, {"id": "center-only"}],
            [{"id": "dupe-place"}, {"id": "north-only"}],
            [{"id": "dupe-place"}],
            [{"id": "north-only"}],
            [{"id": "dupe-place"}],
        ]
        return responses[len(self.search_calls) - 1]

    async def get_place_details(self, place_id: str) -> dict[str, Any]:
        self.detail_calls.append(place_id)
        coordinates = {
            "dupe-place": (0.001, 0.001),
            "center-only": (0.002, 0.002),
            "north-only": (0.003, 0.003),
        }
        lat, lng = coordinates[place_id]
        return {
            "id": place_id,
            "displayName": {"text": place_id.replace("-", " ").title()},
            "formattedAddress": f"{place_id} address",
            "location": {"latitude": lat, "longitude": lng},
            "businessStatus": "OPERATIONAL",
            "types": ["restaurant"],
            "regularOpeningHours": {
                "periods": [
                    {
                        "open": {"day": 1, "hour": 18, "minute": 0},
                        "close": {"day": 2, "hour": 3, "minute": 0},
                    }
                ]
            },
        }


@pytest.mark.asyncio
async def test_search_filters_open_places_and_logs_search(tmp_path: Path) -> None:
    database_path = tmp_path / "test.db"
    initialize_database(database_path)
    fake_client = FakePlacesClient()
    service = SearchService(
        places_client=fake_client,
        cache_service=CacheService(database_path=database_path),
    )
    request = SearchRequest(
        center_lat=0,
        center_lng=0,
        radius_meters=1000,
        place_type="restaurant",
        time_mode="custom",
        query_time="23:30",
        query_date=date(2026, 4, 20),
        timezone="UTC",
    )

    response = await service.search(request)

    assert response.raw_candidate_count == 2
    assert response.deduped_candidate_count == 2
    assert response.open_count == 1
    assert response.coverage_mode == "single_center"
    assert response.results[0].name == "Open Ramen"
    assert response.results[0].closing_time == "Tue 02:00"
    assert response.results[0].minutes_until_close == 150
    assert response.results[0].open_after_23 is True
    assert response.results[0].open_after_midnight is True

    with sqlite3.connect(database_path) as connection:
        search_count = connection.execute("SELECT COUNT(*) FROM searches").fetchone()[0]
        cache_count = connection.execute("SELECT COUNT(*) FROM place_details_cache").fetchone()[0]

    assert search_count == 1
    assert cache_count == 2


@pytest.mark.asyncio
async def test_search_reuses_cached_place_details(tmp_path: Path) -> None:
    database_path = tmp_path / "test.db"
    initialize_database(database_path)
    fake_client = FakePlacesClient()
    service = SearchService(
        places_client=fake_client,
        cache_service=CacheService(database_path=database_path),
    )
    request = SearchRequest(
        center_lat=0,
        center_lng=0,
        radius_meters=1000,
        place_type="restaurant",
        time_mode="custom",
        query_time="23:30",
        query_date=date(2026, 4, 20),
        timezone="UTC",
    )

    await service.search(request)
    await service.search(request)

    assert fake_client.detail_calls == ["open-place", "closed-place"]


@pytest.mark.asyncio
async def test_after_midnight_custom_time_uses_selected_date(tmp_path: Path) -> None:
    database_path = tmp_path / "test.db"
    initialize_database(database_path)
    service = SearchService(
        places_client=FakePlacesClient(),
        cache_service=CacheService(database_path=database_path),
    )
    request = SearchRequest(
        center_lat=0,
        center_lng=0,
        radius_meters=1000,
        place_type="restaurant",
        time_mode="custom",
        query_time="00:30",
        query_date=date(2026, 4, 21),
        timezone="UTC",
    )

    response = await service.search(request)

    assert response.open_count == 1
    assert response.results[0].name == "Open Ramen"
    assert response.results[0].closing_time == "02:00"
    assert response.results[0].minutes_until_close == 90
    assert response.results[0].open_after_23 is True
    assert response.results[0].open_after_midnight is True


@pytest.mark.asyncio
async def test_five_point_coverage_deduplicates_candidates(tmp_path: Path) -> None:
    database_path = tmp_path / "test.db"
    initialize_database(database_path)
    fake_client = FivePointPlacesClient()
    service = SearchService(
        places_client=fake_client,
        cache_service=CacheService(database_path=database_path),
    )
    request = SearchRequest(
        center_lat=0,
        center_lng=0,
        radius_meters=1000,
        place_type="restaurant",
        time_mode="custom",
        query_time="23:30",
        query_date=date(2026, 4, 20),
        timezone="UTC",
        coverage_mode="five_point",
    )

    response = await service.search(request)

    assert len(fake_client.search_calls) == 5
    assert fake_client.search_calls[0][2] == 1000
    assert all(call[2] == 500 for call in fake_client.search_calls[1:])
    assert response.coverage_mode == "five_point"
    assert response.raw_candidate_count == 7
    assert response.deduped_candidate_count == 3
    assert response.open_count == 3
    assert fake_client.detail_calls == ["dupe-place", "center-only", "north-only"]
