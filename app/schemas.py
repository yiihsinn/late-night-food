from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SupportedPlaceType = Literal[
    "restaurant",
    "cafe",
    "ramen_restaurant",
    "snack_bar",
    "fast_food_restaurant",
]
CoverageMode = Literal["single_center", "five_point"]


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    center_lat: float = Field(..., ge=-90, le=90)
    center_lng: float = Field(..., ge=-180, le=180)
    radius_meters: int = Field(default=1500, ge=50, le=50000)
    place_type: SupportedPlaceType = "restaurant"
    time_mode: Literal["now", "custom"] = "now"
    query_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    query_date: date | None = None
    timezone: str | None = Field(default=None, max_length=64)
    coverage_mode: CoverageMode = "single_center"

    @model_validator(mode="after")
    def validate_custom_time(self) -> "SearchRequest":
        if self.time_mode == "custom" and not self.query_time:
            raise ValueError("query_time is required when time_mode is 'custom'")
        if self.time_mode == "custom" and self.query_date is None:
            raise ValueError("query_date is required when time_mode is 'custom'")
        return self


class PlaceResult(BaseModel):
    place_id: str
    name: str
    address: str | None = None
    place_type: str
    open_status: Literal["open"] = "open"
    closing_time: str | None = None
    closing_time_iso: str | None = None
    minutes_until_close: int | None = None
    open_after_23: bool = False
    open_after_midnight: bool = False
    distance_meters: int
    lat: float
    lng: float
    google_maps_uri: str | None = None
    types: list[str] = Field(default_factory=list)


class SearchResponse(BaseModel):
    raw_candidate_count: int
    deduped_candidate_count: int
    open_count: int
    searched_at: str
    center_lat: float
    center_lng: float
    radius_meters: int
    place_type: str
    time_mode: str
    query_time: str | None
    query_date: date | None
    timezone: str | None
    coverage_mode: CoverageMode
    results: list[PlaceResult]


class FrontendConfig(BaseModel):
    google_maps_api_key: str
    maps_enabled: bool


class HealthResponse(BaseModel):
    status: str
    app: str
