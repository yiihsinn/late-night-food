from fastapi import APIRouter, HTTPException

from app.config import get_settings
from app.schemas import FrontendConfig, HealthResponse, SearchRequest, SearchResponse
from app.services.places_api import PlacesApiConfigurationError, PlacesApiError
from app.services.search_service import SearchService
from app.utils.logger import get_logger

router = APIRouter(prefix="/api")
logger = get_logger(__name__)


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(status="ok", app=settings.app_name)


@router.get("/config", response_model=FrontendConfig)
async def frontend_config() -> FrontendConfig:
    api_key = get_settings().google_maps_browser_api_key
    return FrontendConfig(google_maps_api_key=api_key, maps_enabled=bool(api_key))


@router.post("/search", response_model=SearchResponse)
async def search_places(payload: SearchRequest) -> SearchResponse:
    try:
        service = SearchService()
        return await service.search(payload)
    except PlacesApiConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PlacesApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected search failure")
        raise HTTPException(status_code=500, detail="Unexpected search failure") from exc
