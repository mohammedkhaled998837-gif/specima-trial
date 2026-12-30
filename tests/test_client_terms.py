"""New payment terms, and the invoices already out.

An office that agrees new terms with a client usually means the invoices already sent too, so
the tests that matter are that the due date is recomputed from the issue date and the new terms,
that settled and draft invoices are left alone, and that nothing moves without the flag.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.clients import ClientRepository, redate_open_invoices
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, status: str, due: str = "2026-03-30") -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', ?, '2026-02-28', ?,
                  4000, 0, 0, 4000, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, status, due, NOW, NOW),
    )
    return ident


def _due(database: Database, invoice_id: str) -> str:
    return str(database.scalar("SELECT due_date FROM invoices WHERE id = ?", (invoice_id,)))


def test_the_due_date_moves_to_the_issue_date_plus_the_new_terms(database: Database) -> None:
    invoice_id = _invoice(database, suffix="1", status="issued")
    moved = redate_open_invoices(database, actor="nour", client_id=lab_setup.CLIENT, terms_days=15)
    assert moved == [
        {
            "invoice": "INV-1",
            "issue_date": "2026-02-28",
            "from_due": "2026-03-30",
            "to_due": "2026-03-15",
        }
    ]
    assert _due(database, invoice_id) == "2026-03-15"


def test_a_settled_or_draft_invoice_is_left_alone(database: Database) -> None:
    paid = _invoice(database, suffix="2", status="paid")
    draft = _invoice(database, suffix="3", status="draft")
    assert (
        redate_open_invoices(database, actor="nour", client_id=lab_setup.CLIENT, terms_days=15)
        == []
    )
    assert _due(database, paid) == "2026-03-30"
    assert _due(database, draft) == "2026-03-30"


def test_an_invoice_already_on_the_new_terms_is_not_moved(database: Database) -> None:
    _invoice(database, suffix="4", status="issued", due="2026-03-30")
    assert (
        redate_open_invoices(database, actor="nour", client_id=lab_setup.CLIENT, terms_days=30)
        == []
    )


def test_the_client_command_changes_the_terms(database: Database) -> None:
    updated = ClientRepository(database).update(actor="nour", code="NW-1", payment_terms_days=45)
    assert updated.payment_terms_days == 45
    assert ClientRepository(database).by_code_or_fail("NW-1").payment_terms_days == 45
