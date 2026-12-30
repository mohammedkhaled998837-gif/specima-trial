"""One line per account: what was billed, credited, received and still owed.

The rules worth testing are that each figure is read on the report day, that an invoice after that
day is not counted, and that the unapplied money is what the ledger holds and no invoice claimed.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.client_balance import client_balance
from specima.store.clients import ClientRepository
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _invoice(database: Database, *, suffix: str, total: int, paid: int = 0) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-10-01', '2026-10-31', 'issued', '2026-10-05', '2026-11-04',
                  ?, 0, 0, ?, ?, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, total, total, paid, NOW, NOW),
    )
    return invoice_id


def test_the_account_carries_all_five_figures(database: Database) -> None:
    _invoice(database, suffix="a", total=10_000, paid=4_000)
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES ('pay-x', 'REF-X', ?, '2026-10-10', 4000, 'bank_transfer', 'received', ?)
        """,
        (CLIENT, NOW),
    )
    rows = client_balance(database, at=AT)
    assert [
        (row["invoiced_cents"], row["outstanding_cents"], row["received_cents"]) for row in rows
    ] == [(10_000, 6_000, 4_000)]
    assert rows[0]["unapplied_cents"] == 4_000


def test_an_invoice_after_the_report_day_is_not_counted(database: Database) -> None:
    _invoice(database, suffix="b", total=10_000)
    database.execute("UPDATE invoices SET issue_date = '2026-11-02'")
    rows = client_balance(database, at=AT)
    assert rows[0]["invoiced_cents"] == 0


def test_narrowing_keeps_one_account(database: Database) -> None:
    ClientRepository(database).create(actor="nour", code="BAL-1", name="Balance Ltd")
    rows = client_balance(database, at=AT, client_code="BAL-1")
    assert [row["client"] for row in rows] == ["BAL-1"]
