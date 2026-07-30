"""Injectable clock.

Time is a dependency, not a global. A 20-minute TTL is untestable against the
wall clock inside an interview slot, so every expiry test drives ``FakeClock``
instead of sleeping.
"""
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone


class Clock(ABC):
    @abstractmethod
    def now(self) -> datetime:
        ...


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FakeClock(Clock):
    def __init__(self, start: datetime | None = None):
        self._now = start or datetime(2026, 1, 1, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self._now

    def advance(self, **kwargs) -> datetime:
        """advance(minutes=21) -- moves time forward, never backward."""
        self._now += timedelta(**kwargs)
        return self._now
