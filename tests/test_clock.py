"""Clock injection, instant parsing and elapsed-time arithmetic."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from specima.clock import (
    FixedClock,
    SystemClock,
    add_hours,
    add_minutes,
    elapsed_minutes,
    end_of_day,
    format_instant,
    parse_date,
    parse_instant,
    start_of_day,
)
from specima.errors import InputError

LAB = timezone(timedelta(hours=2))
MOMENT = datetime(2026, 3, 14, 7, 40, tzinfo=timezone.utc)


def test_system_clock_reads_aware_utc() -> None:
    clock = SystemClock()
    now = clock.now()
    assert now.utcoffset() == timedelta(0)
    assert (
        clock.today() == datetime.now(tz=LAB).date()
        or clock.today() == datetime.now(tz=timezone.utc).date()
    )


def test_system_clock_uses_its_timezone_for_dates() -> None:
    clock = SystemClock(tz=LAB)
    assert clock.today() == datetime.now(tz=LAB).date()


def test_fixed_clock_is_frozen_and_advances_on_demand() -> None:
    clock = FixedClock(MOMENT)
    assert clock.now() == MOMENT
    assert clock.advance(hours=3).now() == MOMENT + timedelta(hours=3)
    assert clock.now() == MOMENT


def test_fixed_clock_requires_an_aware_instant() -> None:
    with pytest.raises(InputError):
        FixedClock(datetime(2026, 3, 14, 7, 40))


def test_fixed_clock_reports_dates_in_its_zone() -> None:
    clock = FixedClock(datetime(2026, 3, 14, 23, 30, tzinfo=timezone.utc), tz=LAB)
    assert clock.today() == date(2026, 3, 15)


def test_parse_instant_requires_an_offset() -> None:
    assert parse_instant("2026-03-14T07:40:00Z") == MOMENT
    assert parse_instant("2026-03-14T09:40:00+02:00") == MOMENT
    for bad in ("", "2026-03-14T07:40:00", "yesterday", "2026-02-30T00:00:00Z"):
        with pytest.raises(InputError):
            parse_instant(bad)
    with pytest.raises(InputError):
        parse_instant(20260314)  # type: ignore[arg-type]


def test_format_instant_renders_utc_with_z() -> None:
    assert format_instant(MOMENT) == "2026-03-14T07:40:00Z"
    with pytest.raises(InputError):
        format_instant(datetime(2026, 3, 14, 7, 40))


def test_parse_date_accepts_iso_dates_only() -> None:
    assert parse_date("2026-03-14") == date(2026, 3, 14)
    for bad in ("", "14/03/2026", "2026-02-30", "20260314", "2026-W11-6"):
        with pytest.raises(InputError):
            parse_date(bad)


def test_start_and_end_of_day() -> None:
    assert start_of_day(date(2026, 3, 14)) == datetime(2026, 3, 14, tzinfo=timezone.utc)
    assert end_of_day(date(2026, 3, 14)) == datetime(2026, 3, 14, 23, 59, 59, tzinfo=timezone.utc)


def test_elapsed_minutes_is_exact_and_signed() -> None:
    later = MOMENT + timedelta(minutes=95, seconds=30)
    assert elapsed_minutes(MOMENT, later) == 95
    assert elapsed_minutes(later, MOMENT) == -96
    assert elapsed_minutes(MOMENT, MOMENT) == 0


def test_elapsed_minutes_needs_aware_instants() -> None:
    with pytest.raises(InputError):
        elapsed_minutes(datetime(2026, 3, 14), MOMENT)
    with pytest.raises(InputError):
        elapsed_minutes(MOMENT, "2026-03-14")  # type: ignore[arg-type]


def test_add_minutes_and_hours_validate_whole_numbers() -> None:
    assert add_minutes(MOMENT, 30) == MOMENT + timedelta(minutes=30)
    assert add_hours(MOMENT, 48) == MOMENT + timedelta(hours=48)
    with pytest.raises(InputError):
        add_minutes(MOMENT, 1.5)  # type: ignore[arg-type]
    with pytest.raises(InputError):
        add_hours(MOMENT, True)
