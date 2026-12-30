"""The quote funnel: quotes by the month they were issued, and what became of them.

The rules worth testing are that a draft is not in the funnel, that a month is the month of
issue, and that the conversion rate counts accepted quotes against the ones that were sent.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.quote_funnel import quote_funnel

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _quote(database: Database, *, suffix: str, issued: str, status: str, cents: int) -> None:
    tax = cents // 10
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 1000, ?, ?, ?, ?)
        """,
        (
            new_id("qte", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"Q-{suffix}",
            CLIENT,
            status,
            issued,
            issued,
            cents - tax,
            tax,
            cents,
            NOW,
            NOW,
        ),
    )


def test_a_month_counts_what_became_of_its_quotes(database: Database) -> None:
    _quote(database, suffix="a", issued="2026-01-05", status="accepted", cents=1_000)
    _quote(database, suffix="b", issued="2026-01-20", status="declined", cents=2_000)
    _quote(database, suffix="c", issued="2026-01-25", status="sent", cents=3_000)
    rows = quote_funnel(database, since="2026-01-01", until="2026-01-31")
    assert [(row["month"], row["sent"], row["accepted"], row["declined"]) for row in rows] == [
        ("2026-01", 3, 1, 1)
    ]
    assert rows[0]["sent_cents"] == 6_000
    assert rows[0]["accepted_cents"] == 1_000
    assert rows[0]["conversion_bp"] == 3_333


def test_a_draft_is_not_in_the_funnel(database: Database) -> None:
    _quote(database, suffix="d", issued="2026-01-05", status="draft", cents=1_000)
    assert quote_funnel(database, since="2026-01-01", until="2026-01-31") == []


def test_a_month_is_the_month_of_issue(database: Database) -> None:
    _quote(database, suffix="e", issued="2025-12-31", status="accepted", cents=1_000)
    _quote(database, suffix="f", issued="2026-01-01", status="accepted", cents=2_000)
    rows = quote_funnel(database, since="2026-01-01", until="2026-01-31")
    assert [(row["month"], row["accepted_cents"]) for row in rows] == [("2026-01", 2_000)]


def test_an_expired_quote_counts_as_sent_and_not_accepted(database: Database) -> None:
    _quote(database, suffix="g", issued="2026-02-02", status="expired", cents=4_000)
    rows = quote_funnel(database, since="2026-02-01", until="2026-02-28")
    assert [
        (row["sent"], row["accepted"], row["expired"], row["conversion_bp"]) for row in rows
    ] == [(1, 0, 1, 0)]
