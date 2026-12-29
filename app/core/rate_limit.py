"""An in-memory limit on requests: one for each visitor, and one for everyone together.

Counts live in this process, so they restart with the app. That suits one small server; with
several, each would count separately and this would need a shared store.
"""

import math
import time
from collections import Counter, deque
from collections.abc import Callable
from ipaddress import IPv6Address, ip_address, ip_network
from typing import Final

WINDOW_SECONDS: Final = 60


class RateLimiter:
    """Not thread-safe: call it from the event loop only, never from a worker thread."""

    def __init__(
        self, per_visitor: int, in_total: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._per_visitor = per_visitor
        self._in_total = in_total
        self._clock = clock
        # Accepted requests from the last minute, oldest first. Never longer than `in_total`.
        self._recent: deque[tuple[float, str]] = deque()
        self._counts: Counter[str] = Counter()

    def seconds_to_wait(self, visitor: str) -> int:
        """Count this request and return 0, or return how long to wait if over a limit."""
        now = self._clock()
        self._forget_old(now)
        # A visitor over their own limit is refused without using up everyone's allowance.
        if self._counts[visitor] >= self._per_visitor:
            oldest = next(when for when, who in self._recent if who == visitor)
        elif len(self._recent) >= self._in_total:
            oldest = self._recent[0][0]
        else:
            self._recent.append((now, visitor))
            self._counts[visitor] += 1
            return 0
        return math.ceil(WINDOW_SECONDS - (now - oldest))

    def _forget_old(self, now: float) -> None:
        while self._recent and now - self._recent[0][0] >= WINDOW_SECONDS:
            _, visitor = self._recent.popleft()
            self._counts[visitor] -= 1
            if not self._counts[visitor]:
                del self._counts[visitor]


def visitor_key(address: str) -> str:
    """Who to count a request against.

    One home connection usually has a whole /64 block of IPv6 addresses, so the block counts as
    one visitor.
    """
    try:
        ip = ip_address(address)
    except ValueError:
        return "unknown"
    if isinstance(ip, IPv6Address):
        return str(ip_network((ip, 64), strict=False))
    return str(ip)
