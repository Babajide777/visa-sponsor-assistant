from datetime import date

import httpx2
import pytest

from ingestion.errors import UpdateError
from tests.ingestion.conftest import FILE_URL, FakeGovUk, page

PAGE_URL = "https://www.gov.uk/government/publications/register"


def test_downloads_the_file_attached_to_the_page(govuk: FakeGovUk) -> None:
    file = govuk.client().download_csv(PAGE_URL)

    assert (file.url, file.published_on) == (FILE_URL, date(2026, 12, 24))
    assert file.content == govuk.content
    assert govuk.requests == [
        "https://www.gov.uk/api/content/government/publications/register",
        FILE_URL,
    ]


@pytest.mark.parametrize("problem", [httpx2.Response(503), httpx2.ConnectTimeout("slow")])
def test_tries_again_after_a_temporary_problem(
    govuk: FakeGovUk, problem: httpx2.Response | Exception
) -> None:
    govuk.answer_with(problem, problem)

    assert govuk.client().download_csv(PAGE_URL).content == govuk.content
    assert govuk.waits == [2, 4]


def test_gives_up_after_three_attempts(govuk: FakeGovUk) -> None:
    govuk.answer_with(*[httpx2.Response(503)] * 3)

    with pytest.raises(UpdateError, match="answered 503"):
        govuk.client().download_csv(PAGE_URL)
    assert len(govuk.requests) == 3


def test_does_not_repeat_a_request_that_cannot_work(govuk: FakeGovUk) -> None:
    govuk.answer_with(httpx2.Response(404))

    with pytest.raises(UpdateError, match="answered 404"):
        govuk.client().download_csv(PAGE_URL)
    assert len(govuk.requests) == 1


def test_finds_the_new_link_when_the_file_is_replaced_meanwhile(govuk: FakeGovUk) -> None:
    govuk.answer_with(page(), httpx2.Response(301, headers={"location": "//example.com/new"}))

    assert govuk.client().download_csv(PAGE_URL).content == govuk.content
    assert len(govuk.requests) == 4


def test_a_file_link_that_keeps_moving_is_an_error(govuk: FakeGovUk) -> None:
    moved = httpx2.Response(301, headers={"location": "/elsewhere"})
    govuk.answer_with(page(), moved, page(), moved)

    with pytest.raises(UpdateError, match="doesn't lead to a file"):
        govuk.client().download_csv(PAGE_URL)


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (page(files=0), "found 0"),
        (page(files=2), "found 2"),
        (page(content_type="application/pdf"), "found 0"),
        (page(url="https://example.com/register.csv"), "isn't on GOV.UK's file server"),
        (page(url=FILE_URL.replace("https", "http")), "isn't on GOV.UK's file server"),
        (httpx2.Response(200, content="<html>"), "has changed"),
        (httpx2.Response(200, content="{}"), "has changed"),
        (httpx2.Response(301), "has moved"),
    ],
)
def test_a_page_that_looks_different_is_an_error(
    govuk: FakeGovUk, answer: httpx2.Response, message: str
) -> None:
    govuk.answer_with(answer)

    with pytest.raises(UpdateError, match=message):
        govuk.client().download_csv(PAGE_URL)


def test_stops_downloading_a_file_that_is_too_large(govuk: FakeGovUk) -> None:
    govuk.content = b"x" * 5000

    with pytest.raises(UpdateError, match="larger than 4,000 bytes"):
        govuk.client(max_bytes=4000).download_csv(PAGE_URL)
