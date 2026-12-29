"""Measures the employer search on the full register: `python -m evals.sponsor_search`.

It needs a loaded database, so it runs by hand after a change to the search, not on every pull
request. Employers join and leave the register, so expected names that aren't listed are left out.
"""

import csv
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine, select

from app.core.config import get_settings
from app.db.engine import make_engine
from app.db.models import Sponsor
from app.services.sponsors import SponsorSearch, search_sponsors

SEARCHES = Path(__file__).parent / "sponsor_searches.csv"
TOP = 3
MIN_FOUND = 0.95
MAX_P95_MS = 300
REPEATS = 5


@dataclass(frozen=True)
class Report:
    found: int
    expected: int
    misses: list[str]
    not_listed: list[str]
    p95_ms: float

    @property
    def passed(self) -> bool:
        enough = self.expected > 0 and self.found >= self.expected * MIN_FOUND
        return enough and self.p95_ms <= MAX_P95_MS


def evaluate(engine: Engine, path: Path = SEARCHES, repeats: int = REPEATS) -> Report:
    with path.open(encoding="utf-8", newline="") as file:
        searches = list(csv.DictReader(file))
    names = {search["expected"] for search in searches}
    with engine.connect() as connection:
        listed = set(
            connection.scalars(
                select(Sponsor.name).where(
                    Sponsor.name.in_(names), Sponsor.removed_version_id.is_(None)
                )
            )
        )

    found = expected = 0
    misses, not_listed, times = [], [], []
    for search in searches:
        for _ in range(repeats):
            start = time.perf_counter()
            response = search_sponsors(engine, SponsorSearch(search["search"], limit=TOP))
            times.append((time.perf_counter() - start) * 1000)
        top = [result.name for result in response.results]

        if not search["expected"]:
            if any(result.match != "similar" for result in response.results):
                misses.append(f"{search['search']!r} should match nothing, got {top}")
        elif search["expected"] not in listed:
            not_listed.append(search["expected"])
        else:
            expected += 1
            if search["expected"] in top:
                found += 1
            else:
                misses.append(f"{search['search']!r} wants {search['expected']!r}, got {top}")
    p95_ms = statistics.quantiles(times, n=20)[-1]
    return Report(found, expected, misses, not_listed, p95_ms)


def main() -> int:
    engine = make_engine(get_settings())
    try:
        report = evaluate(engine)
    finally:
        engine.dispose()
    for name in report.not_listed:
        print(f"Not on the register now: {name}")
    for miss in report.misses:
        print(f"Miss: {miss}")
    share = report.found / report.expected if report.expected else 0
    print(f"Right employer in the top {TOP}: {report.found} of {report.expected} ({share:.0%})")
    print(f"95% of searches took under {report.p95_ms:.0f} ms")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
