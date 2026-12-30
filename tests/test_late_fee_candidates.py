"""Late invoices that carry no late fee.

The rules worth testing are that an invoice that already had a fee is not listed, that an invoice
not yet due is not listed, and that a fully paid invoice is not listed however late it was.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.late_fee_candidates import late_fee_candidates

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _invoice(
    database: Database, *, suffix: str, due: str, total: int, paid: int, status: str
) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-08-01', '2026-08-31', ?, '2026-08-05', ?,
                  ?, 0, 0, ?, ?, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, status, due, total, total, paid, NOW, NOW),
    )
    return invoice_id


def _fee(database: Database, invoice: str) -> None:
    database.execute(
        """
        INSERT INTO audit_entries (id, at, actor, action, entity_type, entity_id, before_json,
                                   after_json)
        VALUES (?, '2026-10-05T09:00:00Z', 'nour', 'invoice.late_fee', 'invoice', ?, NULL, '{}')
        """,
        (new_id("aud", clock=CLOCK), invoice),
    )


def test_a_late_unpaid_invoice_with_no_fee_is_listed(database: Database) -> None:
    _invoice(database, suffix="a", due="2026-09-05", total=20_000, paid=0, status="issued")
    rows = late_fee_candidates(database, at=AT)
    assert [(row["invoices"], row["owed_cents"], row["worst_days"]) for row in rows] == [
        (1, 20_000, 56)
    ]


def test_an_invoice_that_was_charged_is_not_listed(database: Database) -> None:
    invoice = _invoice(
        database, suffix="b", due="2026-09-05", total=20_000, paid=0, status="issued"
    )
    _fee(database, invoice)
    assert late_fee_candidates(database, at=AT) == []


def test_a_paid_invoice_is_not_listed(database: Database) -> None:
    _invoice(database, suffix="c", due="2026-09-05", total=20_000, paid=20_000, status="paid")
    assert late_fee_candidates(database, at=AT) == []


def test_an_invoice_not_yet_due_is_not_listed(database: Database) -> None:
    _invoice(database, suffix="d", due="2026-11-30", total=20_000, paid=0, status="issued")
    assert late_fee_candidates(database, at=AT) == []
