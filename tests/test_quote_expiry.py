"""Quote expiry: what is about to lapse and what already has.

The rules worth testing are that only quotes still marked sent are listed, that a quote lapsing
today is still inside the horizon, and that a quote answered before its validity is on neither
list.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.quote_expiry import expiring_quotes, lapsed_quotes

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _quote(
    database: Database, *, suffix: str, valid_until: str, status: str = "sent", cents: int = 1_000
) -> None:
    tax = cents // 10
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, '2026-01-01', ?, ?, 1000, ?, ?, ?, ?)
        """,
        (
            new_id("qte", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"Q-{suffix}",
            CLIENT,
            status,
            valid_until,
            cents - tax,
            tax,
            cents,
            NOW,
            NOW,
        ),
    )


def test_a_quote_closing_inside_the_horizon_is_listed(database: Database) -> None:
    _quote(database, suffix="a", valid_until="2026-06-10")
    rows = expiring_quotes(database, at="2026-06-05", days=7)
    assert [(row["quote"], row["days_left"], row["total_cents"]) for row in rows] == [
        ("Q-a", 5, 1_000)
    ]


def test_a_quote_lapsing_today_is_still_inside_the_horizon(database: Database) -> None:
    _quote(database, suffix="b", valid_until="2026-06-05")
    assert [row["days_left"] for row in expiring_quotes(database, at="2026-06-05", days=7)] == [0]


def test_a_quote_that_closed_is_not_about_to_close(database: Database) -> None:
    _quote(database, suffix="c", valid_until="2026-06-01")
    assert expiring_quotes(database, at="2026-06-05", days=7) == []


def test_a_lapsed_quote_is_listed_once_it_has_passed(database: Database) -> None:
    _quote(database, suffix="d", valid_until="2026-06-01")
    _quote(database, suffix="e", valid_until="2026-06-05")
    assert [row["quote"] for row in lapsed_quotes(database, at="2026-06-05")] == ["Q-d"]


def test_an_answered_quote_is_on_neither_list(database: Database) -> None:
    _quote(database, suffix="f", valid_until="2026-06-02", status="accepted")
    _quote(database, suffix="g", valid_until="2026-06-09", status="declined")
    assert lapsed_quotes(database, at="2026-06-05") == []
    assert expiring_quotes(database, at="2026-06-05", days=7) == []


def test_a_negative_horizon_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="cannot be negative"):
        expiring_quotes(database, at="2026-06-05", days=-1)
