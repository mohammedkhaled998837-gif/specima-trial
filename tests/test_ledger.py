"""The ledger: one document per row, with the balance running behind it.

A statement summarises a window and a ledger is the window itself, which is what a client's
accountant asks for when a balance is disputed. The tests that matter are the running balance,
the opening row, the order inside a day, and that a credit note and a payment both take money
off the account.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import NotFoundError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.statements import client_ledger

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, total: int, issued: str) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            ident,
            f"INV-{suffix}",
            lab_setup.CLIENT,
            issued,
            issued,
            issued,
            issued,
            total,
            total,
            NOW,
            NOW,
        ),
    )
    return ident


def _payment(database: Database, *, reference: str, amount: int, on: str) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: b"\x15" * 10),
            reference,
            lab_setup.CLIENT,
            on,
            amount,
            NOW,
        ),
    )


def test_the_balance_runs_behind_the_documents(database: Database) -> None:
    _invoice(database, suffix="1", total=10_000, issued="2026-03-02")
    _payment(database, reference="PAY-L1", amount=4_000, on="2026-03-05")
    rows = client_ledger(database, client_code="NW-1", since="2026-03-01", until="2026-03-31")
    assert [row["kind"] for row in rows] == ["opening", "invoice", "payment"]
    assert rows[-1]["balance_cents"] == 6_000


def test_the_opening_row_is_what_was_owed_before_the_window(database: Database) -> None:
    _invoice(database, suffix="2", total=7_000, issued="2026-02-10")
    rows = client_ledger(database, client_code="NW-1", since="2026-03-01", until="2026-03-31")
    assert rows[0]["document"] == "opening"
    assert rows[0]["balance_cents"] == 7_000


def test_a_credit_note_takes_money_off_the_account(database: Database) -> None:
    invoice_id = _invoice(database, suffix="3", total=10_000, issued="2026-03-02")
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, amount_cents, net_cents, tax_cents, reason,
            issued_on, created_at
        ) VALUES (?, 'CRN-1', ?, 2500, 2500, 0, 'goodwill', '2026-03-04', ?)
        """,
        (new_id("crn", clock=CLOCK, random_source=lambda _: b"\x16" * 10), invoice_id, NOW),
    )
    rows = client_ledger(database, client_code="NW-1", since="2026-03-01", until="2026-03-31")
    assert rows[-1]["kind"] == "credit"
    assert rows[-1]["amount_cents"] == -2_500
    assert rows[-1]["balance_cents"] == 7_500


def test_an_unknown_account_is_a_refusal(database: Database) -> None:
    with pytest.raises(NotFoundError, match="no such client"):
        client_ledger(database, client_code="ZZ-9", since="2026-03-01", until="2026-03-31")
