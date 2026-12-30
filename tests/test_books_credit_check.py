"""The books check watches the credit column the way it watches the paid one.

`credited_cents` is what the balance rule subtracts, and the credit notes are the documents that
make it up. The check compared the paid column against its allocations and left the credited column
unchecked, so a database whose credits had drifted passed the books and every balance report that
subtracts them read wrong.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.books_check import check_books
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)
CHECK = "credited against credit notes"


def _invoice_with_note(database: Database, *, credited: int, note: int) -> None:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x51" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, credited_cents,
            created_at, updated_at
        ) VALUES (?, 'INV-BC-1', ?, '2026-10-01', '2026-10-31', 'part_paid', '2026-10-05',
                  '2026-11-04', 10000, 0, 0, 10000, 0, ?, ?, ?)
        """,
        (invoice_id, CLIENT, credited, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO credit_notes (id, number, invoice_id, reason, amount_cents, issued_on,
                                  created_at)
        VALUES (?, 'CN-BC-1', ?, 'test not chargeable', ?, '2026-10-20', ?)
        """,
        (new_id("crn", clock=CLOCK, random_source=lambda _: b"\x52" * 10), invoice_id, note, NOW),
    )


def test_the_check_is_on_the_list(database: Database) -> None:
    names = [row["check"] for row in check_books(database)]
    assert CHECK in names


def test_a_credited_column_that_agrees_passes(database: Database) -> None:
    _invoice_with_note(database, credited=4000, note=4000)
    findings = {row["check"]: row["findings"] for row in check_books(database)}
    assert findings[CHECK] == 0


def test_a_credited_column_that_disagrees_is_flagged(database: Database) -> None:
    _invoice_with_note(database, credited=0, note=4000)
    findings = {row["check"]: row["findings"] for row in check_books(database)}
    assert findings[CHECK] == 1
