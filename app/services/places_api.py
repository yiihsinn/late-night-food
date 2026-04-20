from typing import Any
from urllib.parse import quote

import httpx

from app.config import get_settings


class PlacesApiError(RuntimeError):
    """Raised when Google Places API returns an unsuccessful response."""


class PlacesApiConfigurationError(PlacesApiError):
    """Raised when the application is missing required Places API configuration."""


class GooglePlacesClient:
    SEARCH_FIELD_MASK = ",".join(
        [
            "places.id",
            "places.displayName",
            "places.formattedAddress",
            "places.location",
            "places.types",
            "places.businessStatus",
            "places.regularOpeningHours.openNow",
            "places.currentOpeningHours.openNow",
            "places.googleMapsUri",
        ]
    )
    DETAILS_FIELD_MASK = ",".join(
        [
            "id",
            "displayName",
            "formattedAddress",
            "location",
            "types",
            "businessStatus",
            "regularOpeningHours",
            "currentOpeningHours",
            "utcOffsetMinutes",
            "googleMapsUri",
        ]
    )

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.google_places_api_key
        self.base_url = (base_url or settings.google_places_base_url).rstrip("/")
        self.timeout_seconds = timeout_seconds

    async def search_nearby(
        self,
        center_lat: float,
        center_lng: float,
        radius_meters: int,
        place_type: str,
        max_results: int = 20,
    ) -> list[dict[str, Any]]:
        self._ensure_configured()
        payload = {
            "includedTypes": [place_type],
            "maxResultCount": max_results,
            "rankPreference": "DISTANCE",
            "locationRestriction": {
                "circle": {
                    "center": {
                        "latitude": center_lat,
                        "longitude": center_lng,
                    },
                    "radius": float(radius_meters),
                }
            },
        }
        headers = self._headers(self.SEARCH_FIELD_MASK)
        data = await self._request_json(
            "POST", "/places:searchNearby", headers=headers, json=payload
        )
        places = data.get("places", [])
        return places if isinstance(places, list) else []

    async def get_place_details(self, place_id: str) -> dict[str, Any]:
        self._ensure_configured()
        resource_id = quote(place_id.removeprefix("places/"), safe="")
        headers = self._headers(self.DETAILS_FIELD_MASK)
        return await self._request_json("GET", f"/places/{resource_id}", headers=headers)

    async def _request_json(
        self,
        method: str,
        path: str,
        headers: dict[str, str],
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.request(method, url, headers=headers, json=json)
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise PlacesApiError("Google Places API request timed out") from exc
        except httpx.HTTPStatusError as exc:
            raise PlacesApiError(self._error_message(exc.response)) from exc
        except httpx.RequestError as exc:
            raise PlacesApiError(f"Google Places API request failed: {exc}") from exc
        except ValueError as exc:
            raise PlacesApiError("Google Places API returned invalid JSON") from exc

        if not isinstance(payload, dict):
            raise PlacesApiError("Google Places API returned an unexpected response")
        return payload

    def _headers(self, field_mask: str) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": field_mask,
        }

    def _ensure_configured(self) -> None:
        if not self.api_key:
            raise PlacesApiConfigurationError(
                "GOOGLE_PLACES_API_KEY or GOOGLE_MAPS_API_KEY is not configured"
            )

    @staticmethod
    def _error_message(response: httpx.Response) -> str:
        try:
            payload = response.json()
        except ValueError:
            return f"Google Places API returned HTTP {response.status_code}"

        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            status = error.get("status")
            if message and status:
                return f"Google Places API {status}: {message}"
            if message:
                return f"Google Places API error: {message}"
        return f"Google Places API returned HTTP {response.status_code}"
