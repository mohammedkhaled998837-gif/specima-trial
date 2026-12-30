"""Reissuing a voided invoice: same lines, new number, priced from the lines.

The rules worth testing are the ones that keep the book honest: only a voided invoice is reissued,
the replacement carries every line the original had, and the tax is recomputed from the lines at the
client's rate rather than copied from the voided document.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _voided(database: Database, *, lines: int = 2) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: b"r" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-VOID', ?, '2026-09-01', '2026-09-30', 'void', '2026-10-01', '2026-10-31',
                  6000, 1400, 840, 6840, 0, ?, ?)
        """,
        (invoice_id, CLIENT, NOW, NOW),
    )
    for position in range(1, lines + 1):
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, quantity,
                unit_price_cents, amount_cents
            ) VALUES (?, ?, ?, 'test', 'Nitrate', 1, 3000, 3000)
            """,
            (f"inl-{position}", invoice_id, position),
        )
    return invoice_id


def test_the_replacement_carries_every_line(database: Database) -> None:
    source = _voided(database)
    after = BillingRepository(database).reissue_invoice(
        actor="nour", invoice_id=source, issued_on="2026-03-10"
    )
    assert after.status == "issued"
    assert after.number != "INV-VOID"
    assert after.net_cents == 6000
    assert after.tax_cents == 840
    assert after.due_date == "2026-04-09"
    lines = database.query_all(
        "SELECT position FROM invoice_lines WHERE invoice_id = ? ORDER BY position", (after.id,)
    )
    assert [int(str(row["position"])) for row in lines] == [1, 2]


def test_an_open_invoice_is_not_reissued(database: Database) -> None:
    source = _voided(database)
    database.execute("UPDATE invoices SET status = 'issued' WHERE id = ?", (source,))
    with pytest.raises(RuleViolation):
        BillingRepository(database).reissue_invoice(
            actor="nour", invoice_id=source, issued_on="2026-03-10"
        )


def test_a_voided_invoice_without_lines_has_nothing_to_reissue(database: Database) -> None:
    source = _voided(database, lines=0)
    with pytest.raises(RuleViolation):
        BillingRepository(database).reissue_invoice(
            actor="nour", invoice_id=source, issued_on="2026-03-10"
        )


def test_the_reissue_is_written_to_the_audit_trail(database: Database) -> None:
    source = _voided(database)
    after = BillingRepository(database).reissue_invoice(
        actor="nour", invoice_id=source, issued_on="2026-03-10"
    )
    entry = database.query_one(
        "SELECT action, entity_id FROM audit_entries WHERE entity_id = ?", (after.id,)
    )
    assert entry is not None
    assert str(entry["action"]).startswith("invoice.")
