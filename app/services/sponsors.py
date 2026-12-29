"""Finds employers in the sponsor register by name."""

from dataclasses import dataclass, replace

from sqlalchemy import Connection, Engine, case, func, literal, or_, select, text
from sqlalchemy.dialects.postgresql import aggregate_order_by

from app.core.exceptions import InvalidSearchError
from app.db.models import Sponsor
from app.schemas.sources import SourceInfo
from app.schemas.sponsors import Match, SponsorResult, SponsorSearchResponse
from app.services.names import search_name
from app.services.sources import get_loaded_source

REGISTER = "sponsor_register"

# How close a spelling must be, from 0 to 1. Lower finds more mistakes, but is slower and noisier.
_WHOLE_NAME_SIMILARITY = 0.4
_PART_NAME_SIMILARITY = 0.5
_TIMEOUT = "5s"

_MATCHES: dict[int, Match] = {0: "exact", 1: "partial", 2: "partial", 3: "similar"}


@dataclass(frozen=True)
class SponsorSearch:
    name: str
    town: str | None = None
    route: str | None = None
    limit: int = 10
    offset: int = 0


def search_sponsors(engine: Engine, search: SponsorSearch) -> SponsorSearchResponse:
    wanted = search_name(" ".join(search.name.split())).removeprefix("the ")
    if sum(character.isalnum() for character in wanted) < 2:  # noqa: PLR2004
        raise InvalidSearchError("Type at least 2 letters or numbers of the employer's name.")

    # One snapshot, so the results and their date can't come from different versions.
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        source = get_loaded_source(connection, REGISTER)
        _set_limits(connection)
        page = _find(connection, wanted, search)
        if not page.results and search.offset:  # past the last page, so count from the first
            first = _find(connection, wanted, replace(search, limit=1, offset=0))
            page = replace(first, results=[])
    return SponsorSearchResponse(
        message=_message(search, page, source),
        results=page.results,
        total=page.total,
        limit=search.limit,
        offset=search.offset,
        source=source,
    )


@dataclass(frozen=True)
class _Page:
    results: list[SponsorResult]
    total: int
    best: Match | None  # the closest match on any page


def _set_limits(connection: Connection) -> None:
    """Set how close a match must be, and how long a search may take, for this transaction."""
    connection.execute(
        text("""
            SELECT set_config('pg_trgm.similarity_threshold', :whole, true),
                   set_config('pg_trgm.word_similarity_threshold', :part, true),
                   set_config('statement_timeout', :timeout, true)
        """),
        {
            "whole": str(_WHOLE_NAME_SIMILARITY),
            "part": str(_PART_NAME_SIMILARITY),
            "timeout": _TIMEOUT,
        },
    )


def _find(connection: Connection, wanted: str, search: SponsorSearch) -> _Page:
    name = Sponsor.search_name
    # Whole words only, so "arm" finds "arm holdings" before "farm foods".
    padded = func.concat(" ", name, " ")
    tier = case(
        (name.in_([wanted, f"the {wanted}"]), 0),
        (padded.startswith(f" {wanted} ", autoescape=True), 1),
        (padded.contains(f" {wanted} ", autoescape=True), 2),
        else_=3,
    )
    whole = func.similarity(name, wanted)
    close = [name.op("%")(wanted)]
    scores = [whole]
    for spelling in _spellings(wanted):
        close.append(literal(spelling).op("<%")(name))
        scores.append(func.word_similarity(spelling, name))

    conditions = [Sponsor.removed_version_id.is_(None), or_(*close)]
    if search.town:
        town = _tidy(search.town)
        conditions.append(or_(func.lower(Sponsor.town) == town, func.lower(Sponsor.county) == town))
    if search.route:
        conditions.append(func.lower(Sponsor.route) == _tidy(search.route))

    order = [
        tier,
        func.greatest(*scores).desc(),
        whole.desc(),
        Sponsor.name,
        Sponsor.town,
        Sponsor.county,
    ]
    # Pick the page first, then fetch the licences for those few employers only.
    page = (
        select(
            Sponsor.name,
            Sponsor.town,
            Sponsor.county,
            tier.label("tier"),
            func.count().over().label("total"),
            func.min(tier).over().label("best"),
            func.row_number().over(order_by=order).label("position"),
        )
        .where(*conditions)
        .group_by(Sponsor.name, name, Sponsor.town, Sponsor.county)
        .order_by(*order)
        .limit(search.limit)
        .offset(search.offset)
        .cte("page")
    )
    licence = func.json_build_object("type_rating", Sponsor.type_rating, "route", Sponsor.route)
    licences = (
        select(func.json_agg(aggregate_order_by(licence, Sponsor.route, Sponsor.type_rating)))
        .where(
            Sponsor.removed_version_id.is_(None),
            Sponsor.name == page.c.name,
            Sponsor.town == page.c.town,
            Sponsor.county == page.c.county,
        )
        .scalar_subquery()
    )
    rows = connection.execute(
        select(page, licences.label("licences")).order_by(page.c.position)
    ).all()
    results = [
        SponsorResult(
            name=row.name,
            town=row.town or None,
            county=row.county or None,
            match=_MATCHES[row.tier],
            licences=row.licences,
        )
        for row in rows
    ]
    if not rows:
        return _Page(results=[], total=0, best=None)
    return _Page(results, total=rows[0].total, best=_MATCHES[rows[0].best])


def _spellings(wanted: str) -> list[str]:
    """The search as typed, and without spaces: "jp morgan" is listed as "JPMorgan"."""
    joined = wanted.replace(" ", "")
    return [wanted, joined] if joined != wanted and len(joined) > 4 else [wanted]  # noqa: PLR2004


def _tidy(value: str) -> str:
    return " ".join(value.split()).lower()


def _message(search: SponsorSearch, page: _Page, source: SourceInfo) -> str:
    """Never says that an employer isn't a sponsor: the register may use another name."""
    published = source.published_on
    when = f"as of {published.day} {published:%B %Y}" if published else "at the last update"
    wanted = f"\u201c{search.name.strip()}\u201d"
    filters = " with these filters" if search.town or search.route else ""
    check = "Entries with the same name can be different companies, so check the town."
    match page.best:
        case "exact":
            return f"{wanted} is on the register{filters} {when}. {check}"
        case "partial":
            return f"Names containing {wanted} are on the register{filters} {when}. {check}"
        case "similar":
            return (
                f"{wanted} was not found on the register{filters} {when}. "
                "These names have a similar spelling."
            )
        case None:
            return (
                f"{wanted} was not found on the register{filters} {when}. "
                "The employer may be listed under another name."
            )
