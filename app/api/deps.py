"""Shared FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine

from app.core.config import Settings
from app.core.exceptions import RateLimitedError
from app.core.rate_limit import RateLimiter, visitor_key


def get_app_settings(request: Request) -> Settings:
    """Settings the running app was built with (lets tests inject their own)."""
    settings: Settings = request.app.state.settings
    return settings


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine
    return engine


# Async, so it runs in the event loop: RateLimiter isn't thread-safe.
async def limit_rate(request: Request) -> None:
    settings: Settings = request.app.state.settings
    limiter: RateLimiter = request.app.state.rate_limiter
    address = request.client.host if request.client else ""
    if settings.client_ip_header:
        address = request.headers.get(settings.client_ip_header, "")
    wait = limiter.seconds_to_wait(visitor_key(address))
    if wait:
        raise RateLimitedError(
            f"Too many requests. Try again in {wait} seconds.", headers={"Retry-After": str(wait)}
        )


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
EngineDep = Annotated[Engine, Depends(get_engine)]
