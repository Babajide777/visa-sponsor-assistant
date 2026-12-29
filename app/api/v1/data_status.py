from fastapi import APIRouter

from app.api.deps import EngineDep
from app.api.responses import error_responses
from app.schemas.sources import DataStatusResponse
from app.services.sources import list_sources

router = APIRouter(tags=["data status"])


@router.get(
    "/data-status",
    summary="How fresh the data is",
    responses=error_responses(429, 500, 503),
)
def data_status(engine: EngineDep) -> DataStatusResponse:
    with engine.connect() as connection:
        sources = list_sources(connection)
    return DataStatusResponse(is_stale=any(source.is_stale for source in sources), sources=sources)
