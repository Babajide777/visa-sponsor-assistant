"""Reads the register of licensed sponsors, and refuses a file that looks wrong."""

import csv
import io
import re
from typing import NamedTuple

from ingestion.errors import RejectedError

COLUMNS = ["Organisation Name", "Town/City", "County", "Type & Rating", "Route"]

# New ratings appear from time to time, so a few that don't fit are allowed.
_TYPE_RATING = re.compile(r"(Temporary )?Worker \(.+\)")
_MAX_ODD_RATINGS = 0.01


class Entry(NamedTuple):
    """One row, with stray spaces removed. Town and county can be empty."""

    name: str
    town: str
    county: str
    type_rating: str
    route: str


def read_register(content: bytes) -> list[Entry]:
    """Every different entry in the file, in file order. The file repeats a few hundred."""
    try:
        text = content.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except (UnicodeDecodeError, csv.Error) as error:
        raise RejectedError(f"The file isn't a readable CSV: {error}") from None

    header = [_tidy(column) for column in rows[0]] if rows else []
    if header != COLUMNS:
        raise RejectedError(f"The columns have changed: {header}")

    entries = [_read_row(number, row) for number, row in enumerate(rows[1:], start=2)]
    odd = sum(not _TYPE_RATING.fullmatch(entry.type_rating) for entry in entries)
    if odd > len(entries) * _MAX_ODD_RATINGS:
        raise RejectedError(f"{odd:,} of {len(entries):,} rows have an unknown type and rating.")
    return list(dict.fromkeys(entries))


def _read_row(number: int, row: list[str]) -> Entry:
    if len(row) != len(COLUMNS):
        raise RejectedError(f"Row {number} has {len(row)} columns instead of {len(COLUMNS)}.")
    entry = Entry(*(_tidy(value) for value in row))
    if not (entry.name and entry.type_rating and entry.route):
        raise RejectedError(f"Row {number} has no name, type and rating, or route.")
    if "\0" in "".join(entry):
        raise RejectedError(f"Row {number} contains a character that can't be stored.")
    return entry


def _tidy(value: str) -> str:
    return " ".join(value.split())
