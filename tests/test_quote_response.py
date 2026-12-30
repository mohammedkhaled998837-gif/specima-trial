"""How long a client takes to answer a quote.

The rules worth testing are that the wait is measured from the issue date to the decision entry,
that a quote with no decision is counted as waiting rather than dropped, and that a client with
two quotes averages over both.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.quote_response import quote_response

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _quote(database: Database, *, suffix: str, issued: str) -> str:
    quote_id = new_id("qte", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, 'sent', ?, '2026-12-31', 10000, 0, 0, 10000, ?, ?)
        """,
        (quote_id, f"Q-{suffix}", CLIENT, issued, NOW, NOW),
    )
    return quote_id


def _decision(database: Database, quote_id: str, *, at: str, action: str = "quote.accept") -> None:
    database.execute(
        """
        INSERT INTO audit_entries (id, at, actor, action, entity_type, entity_id, before_json,
                                   after_json)
        VALUES (?, ?, 'nour', ?, 'quote', ?, NULL, '{}')
        """,
        (new_id("aud", clock=CLOCK), at, action, quote_id),
    )


def test_the_wait_is_measured_from_issue_to_decision(database: Database) -> None:
    quote_id = _quote(database, suffix="a", issued="2026-10-01")
    _decision(database, quote_id, at="2026-10-05T09:00:00Z")
    rows = quote_response(database, since="2026-10-01", until="2026-10-31")
    assert [
        (row["decided"], row["waiting"], row["mean_days"], row["worst_days"]) for row in rows
    ] == [(1, 0, 4, 4)]


def test_a_quote_with_no_decision_is_waiting(database: Database) -> None:
    _quote(database, suffix="b", issued="2026-10-02")
    rows = quote_response(database, since="2026-10-01", until="2026-10-31")
    assert [(row["decided"], row["waiting"], row["mean_days"]) for row in rows] == [(0, 1, 0)]


def test_two_quotes_average_over_both(database: Database) -> None:
    first = _quote(database, suffix="c", issued="2026-10-01")
    second = _quote(database, suffix="d", issued="2026-10-01")
    _decision(database, first, at="2026-10-03T09:00:00Z")
    _decision(database, second, at="2026-10-09T09:00:00Z", action="quote.decline")
    rows = quote_response(database, since="2026-10-01", until="2026-10-31")
    assert [(row["decided"], row["mean_days"], row["worst_days"]) for row in rows] == [(2, 5, 8)]


def test_a_quote_outside_the_window_is_not_counted(database: Database) -> None:
    _quote(database, suffix="e", issued="2026-09-20")
    assert quote_response(database, since="2026-10-01", until="2026-10-31") == []
