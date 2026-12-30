"""A credit note covers a plan installment the way a payment does, on both plan reports.

`report plan-shortfall` and `report plan-history` measure what a plan promised against what has
come in. Counting only the payment allocations chases a client for money a credit note has already
taken off the same invoice, which is the rule `Balance.settled_cents` states for the invoice itself.
Both reports read the cover through one helper, so both count it.
"""

from __future__ import annotations

from lab_setup import CLIENT
from specima.store.db import Database
from specima.store.plan_reports import late_installments, plan_history


def _plan(database: Database, *, paid: int, credited: int) -> str:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-pc', 'INV-PC', ?, '2026-02-01', '2026-02-28', 'part_paid', '2026-03-01',
                  '2026-03-31', 5000, 0, 0, 5000, ?, ?, ?)
        """,
        (CLIENT, paid, "2026-03-01T00:00:00Z", "2026-03-01T00:00:00Z"),
    )
    database.execute(
        """
        INSERT INTO invoice_plans (id, invoice_id, agreed_on, first_on, every_days, installments,
                                   amount_cents, created_at)
        VALUES ('plan-pc', 'inv-pc', '2026-03-01', '2026-03-01', 30, 2, 5000,
                '2026-03-01T00:00:00Z')
        """
    )
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                              created_at)
        VALUES ('pay-pc', 'RC-PC', ?, '2026-03-05', ?, 'bank_transfer', 'allocated',
                '2026-03-05T00:00:00Z')
        """,
        (CLIENT, paid),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES ('alloc-pc', 'pay-pc', 'inv-pc', ?, '2026-03-05T00:00:00Z')
        """,
        (paid,),
    )
    database.execute(
        """
        INSERT INTO credit_notes (id, number, invoice_id, reason, amount_cents, issued_on,
                                  created_at)
        VALUES ('cn-pc', 'CN-PC', 'inv-pc', 'result corrected', ?, '2026-03-10',
                '2026-03-10T00:00:00Z')
        """,
        (credited,),
    )
    return "inv-pc"


def test_the_shortfall_counts_the_credit_as_cover(database: Database) -> None:
    _plan(database, paid=3000, credited=2000)
    assert late_installments(database, at="2026-04-15") == []


def test_the_history_counts_the_credit_as_cover(database: Database) -> None:
    invoice_id = _plan(database, paid=500, credited=2000)
    history = plan_history(database, invoice_id=invoice_id)
    assert len(history) == 1
    assert history[0]["promised_cents"] == 2500
    assert history[0]["paid_cents"] == 2500
    assert history[0]["shortfall_cents"] == 0
