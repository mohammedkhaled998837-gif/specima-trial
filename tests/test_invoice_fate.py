"""What became of the invoices raised each month.

Three rules carry the report: an invoice is classified by what actually happened to it rather than
by a single status, a written-off invoice is read as written off and not merely credited, and the
fates of a month add up to that month's value.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.invoice_fate import invoice_fate

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(
    database: Database, *, suffix: str, total: int, paid: int = 0, status: str = "issued"
) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', ?, '2026-02-10', '2026-03-12',
                  ?, 0, 0, ?, ?, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, status, total, total, paid, NOW, NOW),
    )
    if status == "void":
        database.execute(
            "UPDATE invoices SET voided_on=issue_date,voided_draft=0 WHERE number=?",
            (f"INV-{suffix}",),
        )
    return ident


def test_each_invoice_lands_in_the_fate_that_happened(database: Database) -> None:
    _invoice(database, suffix="a", total=10_000, paid=10_000, status="paid")
    _invoice(database, suffix="b", total=6_000, paid=2_000, status="part_paid")
    _invoice(database, suffix="c", total=4_000)
    rows = invoice_fate(database, since="2026-02-01", until="2026-02-28")
    assert [(row["fate"], row["invoices"], row["value_cents"]) for row in rows] == [
        ("paid", 1, 10_000),
        ("part paid", 1, 6_000),
        ("open", 1, 4_000),
    ]
    assert sum(row["share_bp"] for row in rows) == 10_000


def test_a_written_off_invoice_reads_as_written_off(database: Database) -> None:
    ident = _invoice(database, suffix="d", total=5_000)
    BillingRepository(database).write_off(
        actor="nour", invoice_id=ident, reason="gone", issued_on="2026-02-20"
    )
    rows = invoice_fate(database, since="2026-02-01", until="2026-02-28")
    assert [(row["fate"], row["value_cents"]) for row in rows] == [("written off", 5_000)]


def test_a_voided_invoice_keeps_its_row(database: Database) -> None:
    _invoice(database, suffix="e", total=3_000, status="void")
    rows = invoice_fate(database, since="2026-02-01", until="2026-02-28")
    assert [(row["fate"], row["invoices"]) for row in rows] == [("voided", 1)]
