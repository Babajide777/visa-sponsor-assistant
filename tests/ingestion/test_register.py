import pytest

from ingestion.errors import RejectedError
from ingestion.register import Entry, read_register
from tests.helpers import REGISTER_CSV

HEADER = "Organisation Name,Town/City,County,Type & Rating,Route\r\n"
GOOD = "Acme,London,,Worker (A rating),Skilled Worker\r\n"


def test_reads_the_oddities_in_the_real_file() -> None:
    entries = read_register(REGISTER_CSV.read_bytes())

    assert len(entries) == 9  # ten rows, of which one is a repeat with extra spaces
    assert entries[0] == Entry(
        "Acme Bakery Ltd", "London", "", "Worker (A rating)", "Skilled Worker"
    )
    assert entries[4].name == '"K" Line Example (UK) Limited'
    assert entries[5].name == "Café Zoë Limited"
    assert entries[6].route == "Charity Worker"
    assert entries[7].town == ""


def test_a_byte_order_mark_is_ignored() -> None:
    assert len(read_register(("\ufeff" + HEADER + GOOD).encode())) == 1


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "columns have changed"),
        (HEADER.replace(",County", "") + GOOD, "columns have changed"),
        (HEADER.replace("County,Type & Rating", "Type & Rating,County"), "columns have changed"),
        (HEADER + GOOD + "Acme,London\r\n", "Row 3 has 2 columns"),
        (HEADER + " ,London,,Worker (A rating),Skilled Worker\r\n", "Row 2 has no name"),
        (HEADER + "Acme,London,,,Skilled Worker\r\n", "Row 2 has no name, type"),
        (HEADER + "Ac\0me,London,,Worker (A rating),Skilled Worker\r\n", "can't be stored"),
        (HEADER + "Acme,London,,Skilled Worker,Worker (A rating)\r\n", "unknown type and rating"),
        (HEADER + '"Acme,London', "isn't a readable CSV"),
    ],
)
def test_a_file_that_looks_wrong_is_rejected(content: str, message: str) -> None:
    with pytest.raises(RejectedError, match=message):
        read_register(content.encode())


def test_a_file_in_another_encoding_is_rejected() -> None:
    with pytest.raises(RejectedError, match="isn't a readable CSV"):
        read_register((HEADER + GOOD.replace("Acme", "Café")).encode("cp1252"))


def test_a_few_new_ratings_are_allowed() -> None:
    rows = "".join(GOOD.replace("Acme", f"Acme {number}") for number in range(200))

    assert len(read_register((HEADER + rows + "New,London,,Gold,Scale-up\r\n").encode())) == 201
