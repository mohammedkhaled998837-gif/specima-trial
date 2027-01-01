"""Time, injected rather than read from the environment.

A laboratory lives on instants: a sample was collected at 07:40, received at
09:15, and its hold time for nitrate is 48 hours from collection. Those rules
are testable only if "now" is an argument, so the clock is passed in and the
tests pass a frozen one.

Instants are timezone-aware and normalised to UTC on the way in, and every
duration the domain cares about is expressed in whole minutes so that two
elapsed times never disagree by a floating-point hair.
"""

from __future__ import annotations

from dataclasses import field
from datetime import date, datetime, time, timedelta, timezone
from typing import Protocol

from specima.errors import InputError
from specima.records import record

UTC = timezone.utc
DATE_FORMAT = "%Y-%m-%d"
MAX_HORIZON_DAYS = 3650


class Clock(Protocol):
    """The two readings the domain is allowed to take."""

    def now(self) -> datetime:
        """The current instant, timezone-aware, in UTC."""

    def today(self) -> date:
        """The current calendar date in the laboratory's timezone."""


def _date_in(moment: datetime, tz: timezone) -> date:
    """The calendar date one instant falls on, read in the timezone the caller works in."""
    return moment.astimezone(tz).date()


@record
class SystemClock:
    """The wall clock, with the laboratory's timezone used for calendar dates."""

    tz: timezone = UTC

    def now(self) -> datetime:
        return datetime.now(tz=UTC)

    def today(self) -> date:
        return _date_in(datetime.now(tz=UTC), self.tz)


@record
class FixedClock:
    """A clock frozen at one instant, for tests and reproducible reports."""

    instant: datetime
    tz: timezone = UTC
    _calls: list[datetime] = field(default_factory=list, compare=False, repr=False)

    def __post_init__(self) -> None:
        if self.instant.tzinfo is None:
            raise InputError(
                "a fixed clock needs a timezone-aware instant", instant=str(self.instant)
            )

    def now(self) -> datetime:
        self._calls.append(self.instant)
        return self.instant

    def today(self) -> date:
        return _date_in(self.instant, self.tz)

    def advance(self, **delta: float) -> FixedClock:
        """A new fixed clock moved forward by ``timedelta(**delta)``."""
        return FixedClock(self.instant + timedelta(**delta), self.tz)


def parse_instant(text: str) -> datetime:
    """Parse an ISO 8601 instant and return it in UTC.

    A value with no offset is refused. An unqualified instant means a different
    moment in every laboratory, and guessing would silently move a sample past
    its hold time.
    """
    if not isinstance(text, str):
        raise InputError("instant must be text", value=repr(text))
    candidate = text.strip()
    if not candidate:
        raise InputError("instant is empty")
    normalised = candidate[:-1] + "+00:00" if candidate.endswith("Z") else candidate
    try:
        parsed = datetime.fromisoformat(normalised)
    except ValueError as exc:
        raise InputError("instant must be ISO 8601", value=candidate) from exc
    if parsed.tzinfo is None:
        raise InputError("instant needs an explicit offset", value=candidate)
    return parsed.astimezone(UTC)


def format_instant(instant: datetime) -> str:
    """Render an instant as ISO 8601 in UTC with a ``Z`` suffix."""
    if instant.tzinfo is None:
        raise InputError("instant must be timezone-aware", instant=str(instant))
    return instant.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_date(text: str) -> date:
    """Parse an ISO calendar date (``2026-03-14``) and nothing else."""
    if not isinstance(text, str):
        raise InputError("date must be text", value=repr(text))
    candidate = text.strip()
    if not candidate:
        raise InputError("date is empty")
    try:
        day = date.fromisoformat(candidate)
    except ValueError as exc:
        raise InputError("date must be written as YYYY-MM-DD", value=candidate) from exc
    if day.isoformat() != candidate:  # newer Pythons also read 20260314 and 2026-W11-6
        raise InputError("date must be written as YYYY-MM-DD", value=candidate)
    return day


def start_of_day(day: date) -> datetime:
    """The first instant of a calendar date in UTC."""
    return datetime.combine(day, time.min, tzinfo=UTC)


def end_of_day(day: date) -> datetime:
    """The last second of a calendar date in UTC, counted from the start of the same day."""
    return start_of_day(day) + timedelta(hours=23, minutes=59, seconds=59)


def elapsed_minutes(start: datetime, end: datetime) -> int:
    """Whole minutes between two instants; negative when ``end`` is earlier."""
    _require_aware(start)
    _require_aware(end)
    return int((end - start).total_seconds() // 60)


def add_minutes(instant: datetime, minutes: int) -> datetime:
    """Move an instant by a number of minutes."""
    _require_aware(instant)
    if isinstance(minutes, bool) or not isinstance(minutes, int):
        raise InputError("minutes must be a whole number", minutes=repr(minutes))
    return instant + timedelta(minutes=minutes)


def add_hours(instant: datetime, hours: int) -> datetime:
    """Move an instant by a number of hours."""
    if isinstance(hours, bool) or not isinstance(hours, int):
        raise InputError("hours must be a whole number", hours=repr(hours))
    return add_minutes(instant, hours * 60)


def _require_aware(instant: datetime) -> None:
    if not isinstance(instant, datetime):
        raise InputError("expected an instant", value=repr(instant))
    if instant.tzinfo is None:
        raise InputError("instant must be timezone-aware", instant=str(instant))
