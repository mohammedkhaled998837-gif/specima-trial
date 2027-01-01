"""Whether each account is paying faster than it did a year ago."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.dso_pace import dso_pace

NOW = format_instant(START)


def _settled_invoice(
    database: Database, *, suffix: str, issued: str, paid_on: str, cents: int = 5000
) -> None:
    invoice = f"inv-dp-{suffix}"
    payment = f"pay-dp-{suffix}"
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'paid', ?, ?, ?, 0, 0, ?, ?, ?, ?)
        """,
        (
            invoice,
            f"INV-DP{suffix}",
            CLIENT,
            issued,
            issued,
            issued,
            paid_on,
            cents,
            cents,
            cents,
            NOW,
            NOW,
        ),
    )
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method,
                              status, created_at)
        VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'allocated', ?)
        """,
        (payment, f"DP-{suffix}", CLIENT, paid_on, cents, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (f"alc-dp-{suffix}", payment, invoice, cents, paid_on + "T00:00:00Z"),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _settled_invoice(database, suffix="a", issued="2025-03-01", paid_on="2025-03-21")
    _settled_invoice(database, suffix="b", issued="2026-03-01", paid_on="2026-03-11")
    return database


def test_the_change_is_in_days(bench: Database) -> None:
    rows = dso_pace(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["mean_days"] == 10
    assert rows[0]["prior_mean_days"] == 20
    assert rows[0]["change_days"] == -10


def test_a_client_with_no_history_has_no_change(bench: Database) -> None:
    rows = dso_pace(bench, since="2025-03-01", until="2025-03-31")
    assert rows[0]["prior_settled"] == 0
    assert "change_days" not in rows[0]


def test_a_window_without_settlements_has_no_rows(bench: Database) -> None:
    assert dso_pace(bench, since="2026-09-01", until="2026-09-30") == []
