"""Finds and downloads files published on GOV.UK."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx2

from ingestion.errors import UpdateError

_API = "https://www.gov.uk/api/content"
_FILE_HOST = "assets.publishing.service.gov.uk"
_MAX_BYTES = 50 * 1024 * 1024  # the register is about 11 MB
_ATTEMPTS = 3
_RETRY_STATUSES = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Download:
    url: str
    published_on: date
    content: bytes


class _MovedError(Exception):
    """GOV.UK redirects old file links to the newest file."""


class GovUkClient:
    def __init__(
        self,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_bytes: int = _MAX_BYTES,
    ) -> None:
        self._http = httpx2.Client(
            transport=transport,
            timeout=30,
            headers={"User-Agent": "visa-sponsor-assistant"},
        )
        self._sleep = sleep
        self._max_bytes = max_bytes

    def download_csv(self, page_url: str) -> Download:
        """Download the CSV file currently attached to a GOV.UK page."""
        for _ in range(2):
            url, published_on = self._find_csv(page_url)
            try:
                return Download(url, published_on, self._get(url))
            except _MovedError:
                continue  # a new file was published in between, so look for its link
        raise UpdateError(f"The file link on {page_url} doesn't lead to a file.")

    def _find_csv(self, page_url: str) -> tuple[str, date]:
        try:
            page = json.loads(self._get(_API + urlsplit(page_url).path))
            published = datetime.fromisoformat(page["public_updated_at"]).astimezone(UTC).date()
            urls = [_file_url(file) for file in page["details"]["attachments"]]
        except _MovedError:
            raise UpdateError(f"{page_url} has moved.") from None
        except (ValueError, KeyError, TypeError) as error:
            raise UpdateError(
                f"GOV.UK's description of {page_url} has changed: {error!r}"
            ) from None
        csv_urls = [url for url in urls if url is not None]
        if len(csv_urls) != 1:
            raise UpdateError(f"Expected one CSV file on {page_url}, found {len(csv_urls)}.")
        if urlsplit(csv_urls[0])[:2] != ("https", _FILE_HOST):
            raise UpdateError(f"The file isn't on GOV.UK's file server: {csv_urls[0]}")
        return csv_urls[0], published

    def _get(self, url: str) -> bytes:
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                return self._get_once(url)
            except httpx2.HTTPStatusError as error:
                status = error.response.status_code
                problem = f"GOV.UK answered {status} for {url}"
                if status not in _RETRY_STATUSES:
                    break
            except httpx2.RequestError as error:
                problem = f"Couldn't download {url}: {error!r}"
            if attempt < _ATTEMPTS:
                self._sleep(2**attempt)
        raise UpdateError(problem)

    def _get_once(self, url: str) -> bytes:
        content = bytearray()
        with self._http.stream("GET", url) as response:
            if response.is_redirect:
                raise _MovedError
            response.raise_for_status()
            for chunk in response.iter_bytes():
                content += chunk
                if len(content) > self._max_bytes:
                    raise UpdateError(f"{url} is larger than {self._max_bytes:,} bytes.")
        return bytes(content)


def _file_url(attachment: dict[str, Any]) -> str | None:
    return str(attachment["url"]) if attachment.get("content_type") == "text/csv" else None
