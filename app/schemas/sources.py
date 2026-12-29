from datetime import date, datetime

from pydantic import BaseModel, Field


class SourceInfo(BaseModel):
    """Where an answer came from, and how fresh it is."""

    key: str = Field(examples=["sponsor_register"])
    name: str = Field(examples=["Register of licensed sponsors: workers"])
    url: str = Field(description="The page on GOV.UK.")
    version: int | None = Field(description="The version in use. Null before the first load.")
    published_on: date | None = Field(description="When GOV.UK published this version.")
    checked_at: datetime | None = Field(
        description="When GOV.UK was last checked successfully, even if nothing had changed."
    )
    is_stale: bool = Field(description="True if the last successful check was too long ago.")


class DataStatusResponse(BaseModel):
    is_stale: bool = Field(description="True if any source is stale.")
    sources: list[SourceInfo]
