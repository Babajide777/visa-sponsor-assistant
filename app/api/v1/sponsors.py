from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import EngineDep
from app.api.responses import error_responses
from app.schemas.sponsors import SponsorSearchResponse
from app.services.sponsors import SponsorSearch, search_sponsors

router = APIRouter(prefix="/sponsors", tags=["sponsors"])

_NO_CONTROL_CHARACTERS = r"^[^\x00-\x1f\x7f]+$"


@router.get(
    "",
    summary="Search the register of licensed sponsors by employer name",
    responses=error_responses(422, 429, 500, 503),
)
def search(  # noqa: PLR0913, PLR0917 - one parameter for each query parameter
    engine: EngineDep,
    name: Annotated[
        str,
        Query(
            min_length=2,
            max_length=100,
            pattern=_NO_CONTROL_CHARACTERS,
            description="All or part of the employer's name. Small spelling mistakes are fine.",
            examples=["acme bakery"],
        ),
    ],
    town: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=100,
            pattern=_NO_CONTROL_CHARACTERS,
            description="Only this town or county, as spelled in the register.",
        ),
    ] = None,
    route: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=100,
            pattern=_NO_CONTROL_CHARACTERS,
            description="Only this route, such as Skilled Worker.",
        ),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    offset: Annotated[int, Query(ge=0, le=1000)] = 0,
) -> SponsorSearchResponse:
    return search_sponsors(engine, SponsorSearch(name, town, route, limit, offset))
