"""The chase log read back: did the reminder work.

A reminder is a record of asking, and the only question that matters afterwards is whether the
money arrived. The tests here are about that answer: a payment after the reminder, no payment,
and a payment that was reversed afterwards putting the invoice back among the unpaid.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.reminders import record_reminder, reminders_in_window

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, total: int = 4000) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-28', '2026-03-01',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, total, total, NOW, NOW),
    )
    return ident


def _remind(database: Database, invoice_id: str, *, on: str = "2026-03-05") -> None:
    record_reminder(
        database, actor="nour", invoice_id=invoice_id, sent_on=on, channel="email", note="first"
    )


def _pay(database: Database, invoice_id: str, *, on: str, status: str = "received") -> str:
    payment = new_id("pay", clock=CLOCK, random_source=lambda _: b"\x0e" * 10)
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, 'PAY-R1', ?, ?, 4000, 'bank_transfer', ?, ?)
        """,
        (payment, lab_setup.CLIENT, on, status, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, 4000, ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: b"\x0f" * 10),
            payment,
            invoice_id,
            NOW,
        ),
    )
    return payment


def test_a_reminder_is_listed_with_the_invoice_behind_it(database: Database) -> None:
    invoice_id = _invoice(database, suffix="1")
    _remind(database, invoice_id)
    rows = reminders_in_window(database, since="2026-03-01", until="2026-03-31")
    assert rows == [
        {
            "sent_on": "2026-03-05",
            "invoice": "INV-1",
            "client": "NW-1",
            "channel": "email",
            "reminders": 1,
            "outstanding_cents": 4_000,
            "paid_after": "",
            "note": "first",
        }
    ]


def test_a_payment_after_the_reminder_is_the_answer(database: Database) -> None:
    invoice_id = _invoice(database, suffix="2")
    _remind(database, invoice_id)
    _pay(database, invoice_id, on="2026-03-09")
    rows = reminders_in_window(database, since="2026-03-01", until="2026-03-31")
    assert rows[0]["paid_after"] == "2026-03-09"


def test_a_reversed_payment_puts_the_invoice_back_among_the_unpaid(database: Database) -> None:
    invoice_id = _invoice(database, suffix="3")
    _remind(database, invoice_id)
    _pay(database, invoice_id, on="2026-03-09", status="reversed")
    rows = reminders_in_window(database, since="2026-03-01", until="2026-03-31")
    assert rows[0]["paid_after"] == ""


def test_the_window_is_read_on_the_day_the_reminder_was_sent(database: Database) -> None:
    invoice_id = _invoice(database, suffix="4")
    _remind(database, invoice_id, on="2026-03-12")
    assert reminders_in_window(database, since="2026-02-01", until="2026-02-28") == []
    assert len(reminders_in_window(database, since="2026-03-01", until="2026-03-31")) == 1
