from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.sources import SourceInfo

Match = Literal["exact", "partial", "similar"]


class Licence(BaseModel):
    type_rating: str = Field(examples=["Worker (A rating)"])
    route: str = Field(examples=["Skilled Worker"])


class SponsorResult(BaseModel):
    """Register entries that share a name, town and county."""

    name: str = Field(description="As published by GOV.UK.", examples=["Acme Bakery Ltd"])
    town: str | None
    county: str | None
    match: Match = Field(
        description="exact: the same name, ignoring case, punctuation and endings such as Ltd. "
        "partial: the name contains the search. similar: the spelling is close."
    )
    licences: list[Licence]


class SponsorSearchResponse(BaseModel):
    message: str = Field(description="What the results mean, ready to show to a person.")
    results: list[SponsorResult] = Field(description="Best matches first.")
    total: int = Field(description="Matches on all pages.")
    limit: int
    offset: int
    source: SourceInfo
