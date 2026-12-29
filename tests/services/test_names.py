import pytest

from app.services.names import search_name


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Acme Bakery Ltd", "acme bakery"),
        ("  ACME   BAKERY LIMITED. ", "acme bakery"),
        ("Cake Glory Ltd Ltd", "cake glory"),
        ("F-Secure (UK) Limited", "f secure uk"),
        ("J.P. Example & Co", "jp example and co"),
        ("Café Zoë", "cafe zoe"),
        ("Bob's Kitchen", "bobs kitchen"),
        ("BOB\u2019S KITCHEN", "bobs kitchen"),
        ("BOBâ??S KITCHEN", "bobs kitchen"),
        ("Acme Ltd T/A Bob's Cafe Limited", "acme bobs cafe"),
        ("Acme Limited t/as Bob's", "acme bobs"),
        ("Acme Ltd trading as Bob's", "acme bobs"),
        ("Limited", "limited"),
        ("Limited Edition Prints", "limited edition prints"),
        ("Unlimited", "unlimited"),
        ("北京 Ltd", "北京"),
        ("!!!", "!!!"),
    ],
)
def test_search_name(name: str, expected: str) -> None:
    assert search_name(name) == expected
