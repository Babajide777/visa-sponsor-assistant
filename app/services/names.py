"""Tidies employer names so that small differences in spelling don't hide a match."""

import re
import unicodedata

# GOV.UK's own file has damaged apostrophes, such as "BANKYâ??S KITCHEN LIMITED".
_DAMAGED = re.compile(r"[?â¢]{2,}")
_TRADING_AS = re.compile(r"\bt\s?/\s?as?\b|\btrading as\b")
_NOT_WORDS = re.compile(r"[\W_]+")
_LEGAL_ENDINGS = {"limited", "ltd", "llp", "plc"}


def search_name(name: str) -> str:
    """The form of a name used for searching, never for display.

    "F-Secure (UK) Limited" and "f secure uk ltd." both become "f secure uk".
    """
    # Split accents from their letters, so they can be dropped: é becomes e.
    letters = unicodedata.normalize("NFKD", _DAMAGED.sub("", name)).casefold()
    text = "".join(letter for letter in letters if not unicodedata.combining(letter))
    text = re.sub(r"[.'`\u2018\u2019]", "", text).replace("&", " and ")

    # "Acme Ltd T/A Bob's Cafe" holds two names, and each can have its own ending.
    parts = [_without_ending(part) for part in _TRADING_AS.split(text)]
    return " ".join(part for part in parts if part) or text.strip() or name


def _without_ending(name: str) -> str:
    words = _NOT_WORDS.sub(" ", name).split()
    while len(words) > 1 and words[-1] in _LEGAL_ENDINGS:
        words.pop()
    return " ".join(words)
