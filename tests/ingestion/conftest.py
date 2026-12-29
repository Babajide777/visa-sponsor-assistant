import json
from collections.abc import Iterable

import httpx2
import pytest
from sqlalchemy import Engine

from ingestion.govuk import GovUkClient
from tests.helpers import REGISTER_CSV

FILE_URL = "https://assets.publishing.service.gov.uk/media/1/register.csv"


def page(url: str = FILE_URL, content_type: str = "text/csv", files: int = 1) -> httpx2.Response:
    attachment = {"content_type": content_type, "url": url}
    body = {
        "public_updated_at": "2026-12-24T09:34:17+00:00",
        "details": {"attachments": [attachment] * files},
    }
    return httpx2.Response(200, content=json.dumps(body))


class FakeGovUk:
    """Stands in for GOV.UK. Change `content` to publish a new file."""

    def __init__(self) -> None:
        self.content = REGISTER_CSV.read_bytes()
        self.requests: list[str] = []
        self.waits: list[float] = []
        self._next: list[httpx2.Response | Exception] = []

    def answer_with(self, *answers: httpx2.Response | Exception) -> None:
        """Give these answers first, in order."""
        self._next = list(answers)

    def publish(self, *lines: str) -> None:
        header = REGISTER_CSV.read_text(encoding="utf-8").splitlines()[0]
        self.content = "\r\n".join([header, *lines]).encode()

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(str(request.url))
        if self._next:
            answer = self._next.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        if request.url.host == "www.gov.uk":
            return page()
        return httpx2.Response(200, content=self.content)

    def client(self, **options: int) -> GovUkClient:
        return GovUkClient(httpx2.MockTransport(self._handle), sleep=self.waits.append, **options)


@pytest.fixture
def govuk() -> FakeGovUk:
    return FakeGovUk()


@pytest.fixture
def database(engine: Engine, migrated: object) -> Engine:
    """An engine for a database with every migration applied."""
    return engine


def entries(names: Iterable[str]) -> list[str]:
    return [f"{name},London,,Worker (A rating),Skilled Worker" for name in names]
