"""Listing the invoices, and what each still owes.

The office's first question is which invoices are open, so the tests that matter are that the
balance is the balance rule's figure, that the three narrowings work, and that a status nobody
has is a refusal rather than an empty list.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(
    database: Database,
    *,
    suffix: str,
    status: str = "issued",
    total: int = 4000,
    due: str = "2026-03-30",
) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', ?, '2026-02-28', ?,
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            lab_setup.CLIENT,
            status,
            due,
            total,
            total,
            NOW,
            NOW,
        ),
    )


def test_every_invoice_is_listed_newest_first(database: Database) -> None:
    _invoice(database, suffix="1")
    _invoice(database, suffix="2")
    rows = BillingRepository(database).list_invoices()
    assert [row["number"] for row in rows] == ["INV-2", "INV-1"]
    assert rows[0]["outstanding_cents"] == 4000
    assert rows[0]["client"] == "NW-1"


def test_the_status_narrows_the_list(database: Database) -> None:
    _invoice(database, suffix="3", status="draft")
    _invoice(database, suffix="4", status="paid")
    rows = BillingRepository(database).list_invoices(status="draft")
    assert [row["number"] for row in rows] == ["INV-3"]


def test_the_client_and_the_due_date_narrow_it(database: Database) -> None:
    _invoice(database, suffix="5", due="2026-03-01")
    _invoice(database, suffix="6", due="2026-05-01")
    repo = BillingRepository(database)
    assert [row["number"] for row in repo.list_invoices(client_code="nw-1")] == ["INV-6", "INV-5"]
    assert [row["number"] for row in repo.list_invoices(due_before="2026-03-02")] == ["INV-5"]


def test_a_status_nobody_has_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="unknown invoice status"):
        BillingRepository(database).list_invoices(status="lost")
