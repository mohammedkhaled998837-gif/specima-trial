"""A voided invoice is replaced once, and the schema holds that, not just the service.

Reissuing copies the lines into a new document. Two reissues of the same voided invoice would bill
the client twice for work that was done once, so the replacement names its source and the database
keeps one replacement per source - the same rule `invoices_one_per_quote` keeps for quotes.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation, StorageError
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


@pytest.fixture
def voided(database: Database) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: b"o" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-ONCE', ?, '2026-09-01', '2026-09-30', 'void', '2026-10-01', '2026-10-31',
                  3000, 0, 0, 3000, 0, ?, ?)
        """,
        (invoice_id, CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, quantity, unit_price_cents, amount_cents
        ) VALUES ('inl-once', ?, 1, 'test', 'Nitrate', 1, 3000, 3000)
        """,
        (invoice_id,),
    )
    return invoice_id


def test_the_replacement_names_the_document_it_replaces(database: Database, voided: str) -> None:
    after = BillingRepository(database).reissue_invoice(
        actor="nour", invoice_id=voided, issued_on="2026-03-10"
    )
    row = database.query_one("SELECT reissued_from_id FROM invoices WHERE id = ?", (after.id,))
    assert row is not None
    assert str(row["reissued_from_id"]) == voided


def test_the_same_voided_invoice_is_not_reissued_twice(database: Database, voided: str) -> None:
    billing = BillingRepository(database)
    first = billing.reissue_invoice(actor="nour", invoice_id=voided, issued_on="2026-03-10")
    with pytest.raises(RuleViolation) as refused:
        billing.reissue_invoice(actor="nour", invoice_id=voided, issued_on="2026-03-11")
    assert "already been reissued" in str(refused.value)
    assert first.number in str(refused.value)


def test_the_schema_refuses_a_second_replacement_written_round_the_service(
    database: Database, voided: str
) -> None:
    billing = BillingRepository(database)
    billing.reissue_invoice(actor="nour", invoice_id=voided, issued_on="2026-03-10")
    with pytest.raises(StorageError):
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at,
                reissued_from_id
            ) VALUES ('inv-sneaky', 'INV-SNEAK', ?, '2026-09-01', '2026-09-30', 'draft',
                      '2026-03-11', '2026-04-10', 3000, 0, 0, 3000, 0, ?, ?, ?)
            """,
            (CLIENT, NOW, NOW, voided),
        )
