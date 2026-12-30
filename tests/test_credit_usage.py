"""Credit usage: each client's limit against what it owes.

The rules worth testing are that only open invoices count, that a client with no limit is not
measured against zero, and that an account over its limit says so even when the limit is zero.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.credit_usage import credit_usage
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _limit(database: Database, cents: int | None) -> None:
    database.execute("UPDATE clients SET credit_limit_cents = ? WHERE id = ?", (cents, CLIENT))


def _invoice(
    database: Database, *, suffix: str, cents: int, status: str = "issued", paid: int = 0
) -> str:
    tax = cents // 10
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-07-01', '2026-07-31', ?, '2026-07-02', '2026-08-01',
                  ?, 1000, ?, ?, ?, ?, ?)
        """,
        (
            ident,
            f"INV-{suffix}",
            CLIENT,
            status,
            cents - tax,
            tax,
            cents,
            paid,
            NOW,
            NOW,
        ),
    )
    return ident


def test_the_limit_is_measured_against_what_is_owed(database: Database) -> None:
    _limit(database, 10_000)
    _invoice(database, suffix="a", cents=2_500)
    rows = credit_usage(database, at="2026-07-31")
    assert [(row["limit_cents"], row["outstanding_cents"], row["used_bp"]) for row in rows] == [
        (10_000, 2_500, 2_500)
    ]
    assert rows[0]["state"] == "clear"


def test_an_invoice_that_is_no_longer_owed_does_not_use_the_limit(database: Database) -> None:
    _limit(database, 10_000)
    invoice = _invoice(database, suffix="b", cents=2_500)
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, amount_cents, net_cents, tax_cents, reason, issued_on,
            created_at
        ) VALUES (?, 'CRN-b', ?, 2500, 2250, 250, 'goodwill', '2026-07-10', ?)
        """,
        (new_id("crn", clock=CLOCK, random_source=lambda _: b"\x08" * 10), invoice, NOW),
    )
    assert [row["outstanding_cents"] for row in credit_usage(database, at="2026-07-31")] == [0]


def test_a_client_near_its_limit_says_so(database: Database) -> None:
    _limit(database, 10_000)
    _invoice(database, suffix="c", cents=9_000)
    assert [row["state"] for row in credit_usage(database, at="2026-07-31")] == ["near"]


def test_a_client_past_its_limit_says_so(database: Database) -> None:
    _limit(database, 10_000)
    _invoice(database, suffix="d", cents=12_000)
    rows = credit_usage(database, at="2026-07-31")
    assert [(row["state"], row["used_bp"]) for row in rows] == [("over", 12_000)]


def test_a_client_without_a_limit_is_not_measured_against_zero(database: Database) -> None:
    _limit(database, None)
    _invoice(database, suffix="e", cents=5_000)
    rows = credit_usage(database, at="2026-07-31")
    assert [(row["state"], row["limit_cents"], row["used_bp"]) for row in rows] == [
        ("no limit", "", 0)
    ]


def test_a_limit_of_zero_is_over_as_soon_as_anything_is_owed(database: Database) -> None:
    _limit(database, 0)
    _invoice(database, suffix="f", cents=1_000)
    assert [row["state"] for row in credit_usage(database, at="2026-07-31")] == ["over"]
