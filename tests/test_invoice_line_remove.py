"""Taking a line off a draft invoice, and the money that follows it.

The mirror of adding a charge, so the tests that matter are the same three: only a draft is
edited, the net and the tax are recomputed from the lines that remain, and an invoice cannot
be left charging for nothing.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.db import Database
from specima.store.invoice_charges import add_charge_line, remove_line

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _draft(database: Database, *, tax_bp: int = 0) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x07" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-9', ?, '2026-03-01', '2026-03-31', 'draft', '2026-03-31',
                  '2026-04-30', 0, ?, 0, 0, 0, ?, ?)
        """,
        (ident, lab_setup.CLIENT, tax_bp, NOW, NOW),
    )
    return ident


def _charge(database: Database, invoice_id: str, cents: int, description: str) -> None:
    add_charge_line(
        database,
        actor="nour",
        invoice_id=invoice_id,
        description=description,
        amount_cents=cents,
    )


def test_removing_a_line_recomputes_the_money_from_what_is_left(database: Database) -> None:
    invoice_id = _draft(database, tax_bp=500)
    _charge(database, invoice_id, 4_000, "storage")
    _charge(database, invoice_id, 1_000, "courier")
    after = remove_line(database, actor="nour", invoice_id=invoice_id, position=2)
    assert after["net_cents"] == 4_000
    assert after["tax_cents"] == 200
    assert after["total_cents"] == 4_200


def test_the_removed_line_is_gone_from_the_invoice(database: Database) -> None:
    invoice_id = _draft(database)
    _charge(database, invoice_id, 4_000, "storage")
    _charge(database, invoice_id, 1_000, "courier")
    remove_line(database, actor="nour", invoice_id=invoice_id, position=1)
    rows = database.query_all(
        "SELECT position, description FROM invoice_lines WHERE invoice_id = ?", (invoice_id,)
    )
    assert [(row["position"], row["description"]) for row in rows] == [(2, "courier")]


def test_an_issued_invoice_keeps_its_lines(database: Database) -> None:
    invoice_id = _draft(database)
    _charge(database, invoice_id, 4_000, "storage")
    _charge(database, invoice_id, 1_000, "courier")
    database.execute("UPDATE invoices SET status = 'issued' WHERE id = ?", (invoice_id,))
    with pytest.raises(RuleViolation, match="only a draft invoice loses a line"):
        remove_line(database, actor="nour", invoice_id=invoice_id, position=1)


def test_the_last_line_cannot_be_removed(database: Database) -> None:
    invoice_id = _draft(database)
    _charge(database, invoice_id, 4_000, "storage")
    with pytest.raises(RuleViolation, match="cannot be left with no lines"):
        remove_line(database, actor="nour", invoice_id=invoice_id, position=1)
    assert (
        database.scalar("SELECT count(*) FROM invoice_lines WHERE invoice_id = ?", (invoice_id,))
        == 1
    )


def test_a_position_that_is_not_there_is_refused(database: Database) -> None:
    invoice_id = _draft(database)
    _charge(database, invoice_id, 4_000, "storage")
    _charge(database, invoice_id, 1_000, "courier")
    with pytest.raises(NotFoundError, match="no such line"):
        remove_line(database, actor="nour", invoice_id=invoice_id, position=7)
