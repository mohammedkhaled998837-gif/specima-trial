"""A plan on a voided invoice is not chased and not forecast.

Voiding an invoice says the client does not owe it. A plan agreed before the void would otherwise
keep promising installments in the forecast and keep the client on the shortfall list, which is
money nobody will ever collect. Both plan reports read the invoice's status, not just the plan row.
"""

from __future__ import annotations

from lab_setup import CLIENT
from specima.store.db import Database
from specima.store.plan_reports import late_installments, plan_book


def _voided_plan(database: Database) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-pv', 'INV-PV', ?, '2026-02-01', '2026-02-28', 'void', '2026-03-01',
                  '2026-03-31', 5000, 0, 0, 5000, 0, ?, ?)
        """,
        (CLIENT, "2026-03-01T00:00:00Z", "2026-03-01T00:00:00Z"),
    )
    database.execute(
        """
        INSERT INTO invoice_plans (id, invoice_id, agreed_on, first_on, every_days, installments,
                                   amount_cents, created_at)
        VALUES ('plan-pv', 'inv-pv', '2026-03-01', '2026-03-01', 30, 2, 5000,
                '2026-03-01T00:00:00Z')
        """
    )


def test_a_voided_invoice_is_not_on_the_shortfall_list(database: Database) -> None:
    _voided_plan(database)
    assert late_installments(database, at="2026-04-15") == []


def test_a_voided_invoice_promises_nothing_forward(database: Database) -> None:
    _voided_plan(database)
    assert plan_book(database, at="2026-03-01", months=6) == []
