"""Reusable OpenAPI `responses=` entries, so every documented error uses ErrorResponse."""

from typing import Any

from fastapi import status

from app.schemas.error import ErrorResponse

_DESCRIPTIONS: dict[int, str] = {
    status.HTTP_422_UNPROCESSABLE_CONTENT: "Validation error",
    status.HTTP_429_TOO_MANY_REQUESTS: "Too many requests",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "Unexpected server error",
    status.HTTP_503_SERVICE_UNAVAILABLE: "The data isn't available",
}


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    return {
        code: {"model": ErrorResponse, "description": _DESCRIPTIONS[code]} for code in status_codes
    }
