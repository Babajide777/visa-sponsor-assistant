import pytest

from app.core.rate_limit import RateLimiter, visitor_key


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


def test_a_visitor_over_the_limit_waits_for_their_oldest_request(clock: Clock) -> None:
    limiter = RateLimiter(per_visitor=2, in_total=100, clock=clock)
    assert limiter.seconds_to_wait("a") == 0
    clock.now += 20
    assert limiter.seconds_to_wait("a") == 0

    assert limiter.seconds_to_wait("a") == 40
    assert limiter.seconds_to_wait("b") == 0

    clock.now += 40
    assert limiter.seconds_to_wait("a") == 0
    assert limiter.seconds_to_wait("a") == 20


def test_everyone_together_has_a_limit(clock: Clock) -> None:
    limiter = RateLimiter(per_visitor=2, in_total=3, clock=clock)

    waits = [limiter.seconds_to_wait(visitor) for visitor in "abcd"]

    assert waits == [0, 0, 0, 60]


def test_refused_requests_do_not_use_up_the_shared_limit(clock: Clock) -> None:
    limiter = RateLimiter(per_visitor=1, in_total=2, clock=clock)
    for _ in range(50):
        limiter.seconds_to_wait("greedy")

    assert limiter.seconds_to_wait("someone else") == 0


@pytest.mark.parametrize(
    ("address", "key"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:bbbb::9", "2001:db8:1:2::/64"),
        ("", "unknown"),
        ("not an address", "unknown"),
    ],
)
def test_visitor_key(address: str, key: str) -> None:
    assert visitor_key(address) == key
