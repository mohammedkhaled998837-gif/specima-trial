"""Whether each client pays more or less for a test than last period."""

from __future__ import annotations

from lab_setup import CLIENT
from specima.store.client_price_drift import client_price_drift
from specima.store.db import Database


def _invoice(database: Database, number: str, issued_on: str, amount: int) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            f"inv-{number}",
            number,
            CLIENT,
            issued_on,
            issued_on,
            issued_on,
            issued_on,
            amount,
            amount,
            f"{issued_on}T00:00:00Z",
            f"{issued_on}T00:00:00Z",
        ),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, quantity, unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'test', 'Nitrate', 1, ?, ?)
        """,
        (f"inl-{number}", f"inv-{number}", amount, amount),
    )


def test_the_price_is_read_twice(database: Database) -> None:
    _invoice(database, "INV-PD1", "2026-02-10", 2000)
    _invoice(database, "INV-PD2", "2026-03-10", 3000)
    rows = client_price_drift(database, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["tests"] == 1
    assert rows[0]["mean_cents"] == 3000
    assert rows[0]["prior_mean_cents"] == 2000
    assert rows[0]["change_cents"] == 1000


def test_a_client_with_nothing_billed_now_is_left_out(database: Database) -> None:
    _invoice(database, "INV-PD3", "2026-02-10", 2000)
    assert client_price_drift(database, since="2026-03-01", until="2026-03-31") == []
