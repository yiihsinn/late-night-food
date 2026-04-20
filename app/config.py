from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "late-night-food-map"
    google_maps_browser_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GOOGLE_MAPS_BROWSER_API_KEY", "GOOGLE_MAPS_API_KEY"),
    )
    google_places_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GOOGLE_PLACES_API_KEY", "GOOGLE_MAPS_API_KEY"),
    )
    google_places_base_url: str = Field(
        default="https://places.googleapis.com/v1",
        validation_alias="GOOGLE_PLACES_BASE_URL",
    )
    database_path: str = Field(
        default="data/late_night_food.db",
        validation_alias="DATABASE_PATH",
    )
    details_cache_ttl_days: int = Field(default=30, validation_alias="DETAILS_CACHE_TTL_DAYS")
    cors_allowed_origins: str = Field(
        default="http://localhost:8000,http://127.0.0.1:8000",
        validation_alias="CORS_ALLOWED_ORIGINS",
    )

    @property
    def absolute_database_path(self) -> Path:
        path = Path(self.database_path)
        return path if path.is_absolute() else PROJECT_ROOT / path

    @property
    def frontend_dir(self) -> Path:
        return PROJECT_ROOT / "frontend"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
