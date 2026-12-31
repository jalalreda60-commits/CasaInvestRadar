"""Horloge injectable : les tests utilisent une horloge fixe."""
from datetime import datetime, timezone


class Clock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FixedClock(Clock):
    def __init__(self, at: datetime) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at

    def set(self, at: datetime) -> None:
        self.at = at


_clock: Clock = Clock()


def get_clock() -> Clock:
    return _clock


def set_clock(c: Clock) -> None:
    global _clock
    _clock = c
