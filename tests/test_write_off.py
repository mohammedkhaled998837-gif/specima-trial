"""Writing an invoice off: the debt goes, the document stays.

The credit note is the record an auditor asks for, so what these tests pin is that the
invoice keeps its total, the credit carries a number, the status follows the balance rule,
and a partial payment leaves only the rest to be written off.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.migrations import apply_migrations

START = datetime(2026, 6, 30, 7, 0, tzinfo=timezone.utc)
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
        ) VALUES (?, 'NW-1', 'Northline', 0, 30, ?, ?)
        """,
        (CLIENT, now, now),
    )
    yield handle
    handle.close()


def _invoice(database: Database, *, total: int = 10000, status: str = "issued") -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda n: b"\x02" * n)
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, 'INV-7', ?, '2026-05-01', '2026-05-31', ?, '2026-05-31', '2026-06-30',
                  ?, 0, 0, ?, ?, ?)
        """,
        (invoice_id, CLIENT, status, total, total, now, now),
    )
    return invoice_id


def test_a_write_off_credits_the_whole_balance(database: Database) -> None:
    invoice_id = _invoice(database)
    after = BillingRepository(database).write_off(
        actor="nour", invoice_id=invoice_id, reason="client insolvent", issued_on="2026-06-30"
    )
    assert after.total_cents == 10000, "the invoice keeps what it was issued for"
    assert after.credited_cents == 10000
    assert after.outstanding_cents == 0
    assert after.status == "paid", "the balance rule settles a fully credited invoice"
    notes = BillingRepository(database).credit_notes(invoice_id)
    assert len(notes) == 1
    assert notes[0]["reason"] == "client insolvent"
    assert notes[0]["amount_cents"] == 10000


def test_a_write_off_credits_only_what_is_still_owed(database: Database) -> None:
    invoice_id = _invoice(database, total=10000)
    repo = BillingRepository(database)
    payment = repo.record_payment(
        actor="nour",
        client_id=CLIENT,
        amount="40.00",
        method="bank_transfer",
        received_on="2026-06-20",
        reference="PAY-PART",
    )
    repo.allocate(actor="nour", payment_id=payment, invoice_id=invoice_id, amount="40.00")
    after = repo.write_off(
        actor="nour", invoice_id=invoice_id, reason="rest uncollectable", issued_on="2026-06-30"
    )
    assert after.credited_cents == 6000
    assert after.paid_cents == 4000
    assert after.outstanding_cents == 0


def test_a_settled_invoice_cannot_be_written_off(database: Database) -> None:
    invoice_id = _invoice(database, status="paid")
    database.execute("UPDATE invoices SET paid_cents = total_cents WHERE id = ?", (invoice_id,))
    with pytest.raises(RuleViolation, match="owes nothing"):
        BillingRepository(database).write_off(
            actor="nour", invoice_id=invoice_id, reason="nothing", issued_on="2026-06-30"
        )


def test_the_write_off_is_audited(database: Database) -> None:
    invoice_id = _invoice(database)
    BillingRepository(database).write_off(
        actor="nour", invoice_id=invoice_id, reason="insolvent", issued_on="2026-06-30"
    )
    entry = database.query_one(
        "SELECT actor, after_json FROM audit_entries WHERE action = 'invoice.write_off'"
    )
    assert entry is not None
    assert entry["actor"] == "nour"
    assert '"outstanding_cents": 0' in str(entry["after_json"])
