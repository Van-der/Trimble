"""FakeClock semantics -- the whole expiry suite depends on these."""
from datetime import datetime, timezone

from app.domain.clock import FakeClock, SystemClock


def test_fake_clock_is_frozen_until_advanced():
    clock = FakeClock()
    assert clock.now() == clock.now()


def test_advance_moves_time_forward():
    clock = FakeClock(start=datetime(2026, 1, 1, tzinfo=timezone.utc))
    clock.advance(minutes=21)
    assert clock.now() == datetime(2026, 1, 1, 0, 21, tzinfo=timezone.utc)


def test_advance_accumulates():
    clock = FakeClock(start=datetime(2026, 1, 1, tzinfo=timezone.utc))
    clock.advance(minutes=10)
    clock.advance(minutes=15)
    assert clock.now() == datetime(2026, 1, 1, 0, 25, tzinfo=timezone.utc)


def test_system_clock_is_timezone_aware():
    # Naive datetimes would break comparison against stored absolute expiries.
    assert SystemClock().now().tzinfo is not None
