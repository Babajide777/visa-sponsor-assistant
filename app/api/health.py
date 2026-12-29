"""Unversioned health checks for Docker and the hosting platform.

- /health/live:  the process is up. Never touches the database, so the host can call it often
                 without keeping a sleeping database awake.
- /health/ready: the database answers, so the app can serve requests.
"""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import EngineDep, SettingsDep, limit_rate
from app.api.responses import error_responses
from app.core.logging import get_logger
from app.schemas.health import LivenessResponse, ReadinessResponse

logger = get_logger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", summary="Liveness probe")
async def live() -> LivenessResponse:
    return LivenessResponse()


# A plain function, so FastAPI runs it in a thread and a slow database can't block other requests.
@router.get(
    "/ready",
    summary="Readiness probe",
    dependencies=[Depends(limit_rate)],
    responses={
        **error_responses(429),
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse},
    },
)
def ready(response: Response, engine: EngineDep, settings: SettingsDep) -> ReadinessResponse:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        # The reason goes to the logs only: it can name the database host and user.
        logger.error("database_check_failed", error=str(error))
        is_ready = False
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    else:
        is_ready = True
    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        version=settings.app_version,
        environment=settings.environment,
        checks={"database": "ok" if is_ready else "fail"},
    )
