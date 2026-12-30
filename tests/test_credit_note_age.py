"""How long after the invoice the correction arrived.

Three rules carry the report: the clock starts at the invoice the note corrects, the mean is over
the notes issued inside the window, and the worst note is the longest wait rather than the largest
amount.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.credit_note_age import credit_note_age
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str, issued: str) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, 10000, 0, 0, 10000, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, issued, issued, issued, issued, NOW, NOW),
    )
    return ident


def _note(
    database: Database, *, invoice_id: str, suffix: str, issued: str, amount: int = 500
) -> None:
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, reason, amount_cents, issued_on, created_at
        ) VALUES (?, ?, ?, 'retest', ?, ?, ?)
        """,
        (f"crn-{suffix}", f"CR-{suffix}", invoice_id, amount, issued, NOW),
    )


def test_the_wait_is_counted_from_the_invoice(database: Database) -> None:
    first = _invoice(database, suffix="a", issued="2026-02-01")
    second = _invoice(database, suffix="b", issued="2026-02-01")
    _note(database, invoice_id=first, suffix="1", issued="2026-02-03")
    _note(database, invoice_id=second, suffix="2", issued="2026-02-11")
    rows = credit_note_age(database, since="2026-02-01", until="2026-02-28")
    assert [(row["notes"], row["mean_days"], row["worst_days"]) for row in rows] == [(2, 6, 10)]


def test_a_note_issued_before_its_invoice_reads_as_zero(database: Database) -> None:
    invoice = _invoice(database, suffix="c", issued="2026-02-10")
    _note(database, invoice_id=invoice, suffix="3", issued="2026-02-05")
    rows = credit_note_age(database, since="2026-02-01", until="2026-02-28")
    assert rows[0]["mean_days"] == 0


def test_a_window_without_notes_says_nothing(database: Database) -> None:
    _invoice(database, suffix="d", issued="2026-05-01")
    assert credit_note_age(database, since="2026-02-01", until="2026-02-28") == []
