"""A hand-written charge on a draft invoice, and the arithmetic it must not break.

The invoice's money is recomputed from its lines, so the rule to test is that
`net + tax = total` still holds afterwards and that the tax is the invoice's own rate -
not a rate chosen at the till.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError, NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.db import Database
from specima.store.invoice_charges import add_charge_line
from specima.store.invoice_lines import lines_for_invoice
from specima.store.migrations import apply_migrations

START = datetime(2026, 4, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    now = format_instant(START)
    handle.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline', 1400, 30, ?, ?)
        """,
        (CLIENT, now, now),
    )
    yield handle
    handle.close()


def _invoice(database: Database, *, status: str = "draft") -> str:
    now = format_instant(START)
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda n: b"\x03" * n)
    line_id = new_id("inv", clock=CLOCK, random_source=lambda n: b"\x04" * n)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, 'INV-1', ?, '2026-04-01', '2026-04-30', ?, '2026-04-30',
                  '2026-05-30', 10000, 1400, 1400, 11400, ?, ?)
        """,
        (invoice_id, CLIENT, status, now, now),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id,
            quantity, unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'test', 'Released test', NULL, 1, 10000, 10000)
        """,
        (line_id, invoice_id),
    )
    return invoice_id


def test_a_charge_is_added_and_the_money_is_recomputed(database: Database) -> None:
    invoice_id = _invoice(database)
    after = add_charge_line(
        database,
        actor="nour",
        invoice_id=invoice_id,
        description="one month of storage",
        amount_cents=4000,
    )
    assert after["net_cents"] == 14000
    assert after["tax_cents"] == 1960
    assert after["total_cents"] == 15960
    rows = lines_for_invoice(database, invoice_id=invoice_id)
    assert len(rows) == 2
    assert rows[-1]["kind"] == "surcharge"
    assert rows[-1]["description"] == "one month of storage"
    assert rows[-1]["position"] == 2
    stored = database.query_one(
        "SELECT net_cents, tax_cents, total_cents FROM invoices WHERE id = ?", (invoice_id,)
    )
    assert stored is not None
    assert int(str(stored["total_cents"])) == int(str(stored["net_cents"])) + int(
        str(stored["tax_cents"])
    )


def test_an_issued_invoice_takes_no_new_line(database: Database) -> None:
    invoice_id = _invoice(database, status="issued")
    with pytest.raises(RuleViolation, match="only a draft invoice"):
        add_charge_line(
            database, actor="nour", invoice_id=invoice_id, description="late fee", amount_cents=100
        )


def test_a_charge_must_be_positive(database: Database) -> None:
    invoice_id = _invoice(database)
    with pytest.raises(InputError, match="must be positive"):
        add_charge_line(
            database, actor="nour", invoice_id=invoice_id, description="nothing", amount_cents=0
        )


def test_an_unknown_invoice_is_refused(database: Database) -> None:
    with pytest.raises(NotFoundError, match="no such invoice"):
        add_charge_line(
            database,
            actor="nour",
            invoice_id=new_id("inv", clock=CLOCK, random_source=lambda n: b"\x02" * n),
            description="x",
            amount_cents=100,
        )


def test_the_charge_is_audited(database: Database) -> None:
    invoice_id = _invoice(database)
    add_charge_line(
        database, actor="nour", invoice_id=invoice_id, description="disposal", amount_cents=1500
    )
    entry = database.query_one(
        "SELECT after_json FROM audit_entries WHERE action = 'invoice.add_line'"
    )
    assert entry is not None
    assert "disposal" in str(entry["after_json"])
