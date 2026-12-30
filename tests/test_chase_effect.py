"""Chase effect: which accounts pay after a reminder.

The rules worth testing are that an invoice chased twice counts once as an invoice, that an invoice
paid after a reminder counts as paid, and that an invoice still unpaid stays in the open column.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.reminders import chase_effect

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str, total: int) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-09-01', '2026-09-30', 'issued', '2026-10-02', '2026-11-01',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, total, total, NOW, NOW),
    )
    return invoice_id


def _reminder(database: Database, invoice: str, *, suffix: str, sent_on: str) -> None:
    database.execute(
        """
        INSERT INTO invoice_reminders (id, invoice_id, sent_on, channel, note, created_at)
        VALUES (?, ?, ?, 'email', 'chased', ?)
        """,
        (
            new_id("rmd", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            invoice,
            sent_on,
            NOW,
        ),
    )


def _payment(database: Database, invoice: str, *, suffix: str, received_on: str) -> None:
    payment = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, 1000, 'bank_transfer', 'allocated', ?)
        """,
        (payment, f"REF-{suffix}", CLIENT, received_on, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, 1000, ?)
        """,
        (new_id("aud", clock=CLOCK), payment, invoice, NOW),
    )


def test_a_chased_invoice_counts_once(database: Database) -> None:
    invoice = _invoice(database, suffix="a", total=5_000)
    _reminder(database, invoice, suffix="a", sent_on="2026-10-05")
    _reminder(database, invoice, suffix="b", sent_on="2026-10-12")
    _payment(database, invoice, suffix="a", received_on="2026-10-07")
    rows = chase_effect(database, since="2026-10-01", until="2026-10-31")
    assert [
        (row["reminders"], row["invoices"], row["paid_after"], row["paid_bp"]) for row in rows
    ] == [(2, 1, 1, 10_000)]


def test_an_unpaid_chased_invoice_stays_open(database: Database) -> None:
    invoice = _invoice(database, suffix="b", total=5_000)
    _reminder(database, invoice, suffix="c", sent_on="2026-10-05")
    rows = chase_effect(database, since="2026-10-01", until="2026-10-31")
    assert [(row["paid_after"], row["still_open"], row["paid_bp"]) for row in rows] == [(0, 1, 0)]


def test_a_reminder_outside_the_window_is_not_counted(database: Database) -> None:
    invoice = _invoice(database, suffix="c", total=5_000)
    _reminder(database, invoice, suffix="d", sent_on="2026-09-05")
    assert chase_effect(database, since="2026-10-01", until="2026-10-31") == []
