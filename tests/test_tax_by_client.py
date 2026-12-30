"""The tax charged to each account, quarter by quarter.

Three rules carry the report: a quarter is worked out from the issue date, the effective rate comes
from the money rather than the rate column, and a draft or a voided invoice carries no tax at all.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.tax_by_client import tax_by_client

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(
    database: Database,
    *,
    suffix: str,
    net: int,
    tax: int,
    issued: str,
    status: str = "issued",
    client_id: str = CLIENT,
) -> None:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1400, ?, ?, 0, ?, ?)
        """,
        (
            ident,
            f"INV-{suffix}",
            client_id,
            issued,
            issued,
            status,
            issued,
            issued,
            net,
            tax,
            net + tax,
            NOW,
            NOW,
        ),
    )


def test_the_quarter_and_the_effective_rate_are_computed(database: Database) -> None:
    _invoice(database, suffix="a", net=10_000, tax=1_400, issued="2026-02-10")
    _invoice(database, suffix="b", net=10_000, tax=1_400, issued="2026-03-10")
    _invoice(database, suffix="c", net=10_000, tax=1_500, issued="2026-05-10")
    rows = tax_by_client(database, since="2026-01-01", until="2026-06-30")
    assert [(row["quarter"], row["invoices"]) for row in rows] == [("2026-Q1", 2), ("2026-Q2", 1)]
    assert rows[0]["tax_cents"] == 2800
    assert rows[0]["effective_bp"] == 1400


def test_a_draft_and_a_voided_invoice_carry_no_tax(database: Database) -> None:
    _invoice(database, suffix="d", net=10_000, tax=1_400, issued="2026-02-10", status="draft")
    _invoice(database, suffix="e", net=10_000, tax=1_400, issued="2026-02-10", status="void")
    assert tax_by_client(database, since="2026-01-01", until="2026-06-30") == []


def test_each_account_keeps_its_own_row(database: Database) -> None:
    second = ClientRepository(database).create(actor="nour", code="TX-2", name="Second Ltd")
    _invoice(database, suffix="f", net=10_000, tax=1_400, issued="2026-02-10")
    _invoice(database, suffix="g", net=5_000, tax=700, issued="2026-02-11", client_id=second.id)
    rows = tax_by_client(database, since="2026-01-01", until="2026-06-30")
    assert [row["client"] for row in rows] == ["NW-1", "TX-2"]


def test_the_window_bounds_the_quarters(database: Database) -> None:
    _invoice(database, suffix="h", net=10_000, tax=1_400, issued="2025-11-10")
    assert tax_by_client(database, since="2026-01-01", until="2026-06-30") == []
