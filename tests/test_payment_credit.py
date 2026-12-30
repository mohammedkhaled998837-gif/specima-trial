"""Spending a client's unapplied money on one invoice.

The rules that matter: the oldest money goes first, the invoice takes only what it owes, and a
client with nothing unapplied is refused rather than silently skipped.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.errors import NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.migrations import apply_migrations

START = datetime(2026, 7, 10, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
OTHER = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x02" * n)
NOW = format_instant(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    for ident, code in ((CLIENT, "NW-1"), (OTHER, "ST-1")):
        handle.execute(
            """
            INSERT INTO clients (id, code, name, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (ident, code, code, NOW, NOW),
        )
    yield handle
    handle.close()


def _invoice(database: Database, *, suffix: str = "A", cents: int = 10_000) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-06-01', '2026-06-30', 'issued', '2026-06-30', '2026-07-30',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, cents, cents, NOW, NOW),
    )
    return ident


def _payment(
    database: Database, *, suffix: str = "A", on: str = "2026-07-01", cents: int = 5_000
) -> str:
    ident = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
        """,
        (ident, f"PAY-{suffix}", CLIENT, on, cents, NOW),
    )
    return ident


def test_the_oldest_money_is_spent_first(database: Database) -> None:
    _payment(database, suffix="a", on="2026-06-01", cents=2_000)
    _payment(database, suffix="b", on="2026-07-01", cents=4_000)
    invoice_id = _invoice(database, cents=5_000)
    result = BillingRepository(database).apply_credit(
        actor="nour", client_code="NW-1", invoice_id=invoice_id
    )
    assert [row["reference"] for row in result["applied"]] == ["PAY-a", "PAY-b"]
    assert result["applied_cents"] == 5_000
    assert result["uncovered_cents"] == 0
    assert result["status"] == "paid"


def test_a_short_credit_leaves_the_rest_owed(database: Database) -> None:
    _payment(database, suffix="c", cents=3_000)
    invoice_id = _invoice(database, cents=10_000)
    result = BillingRepository(database).apply_credit(
        actor="nour", client_code="NW-1", invoice_id=invoice_id
    )
    assert result["applied_cents"] == 3_000
    assert result["uncovered_cents"] == 7_000
    assert result["outstanding_cents"] == 7_000


def test_an_amount_narrows_what_is_applied(database: Database) -> None:
    _payment(database, suffix="d", cents=5_000)
    invoice_id = _invoice(database, cents=10_000)
    result = BillingRepository(database).apply_credit(
        actor="nour", client_code="NW-1", invoice_id=invoice_id, amount_cents=2_500
    )
    assert result["applied_cents"] == 2_500
    assert result["outstanding_cents"] == 7_500


def test_an_amount_above_the_balance_is_refused(database: Database) -> None:
    _payment(database, suffix="e", cents=5_000)
    invoice_id = _invoice(database, cents=1_000)
    with pytest.raises(RuleViolation, match="more than the invoice owes"):
        BillingRepository(database).apply_credit(
            actor="nour", client_code="NW-1", invoice_id=invoice_id, amount_cents=2_000
        )


def test_another_clients_invoice_is_refused(database: Database) -> None:
    _payment(database, suffix="f", cents=5_000)
    invoice_id = _invoice(database, cents=1_000)
    database.execute("UPDATE invoices SET client_id = ? WHERE id = ?", (OTHER, invoice_id))
    with pytest.raises(RuleViolation, match="another client"):
        BillingRepository(database).apply_credit(
            actor="nour", client_code="NW-1", invoice_id=invoice_id
        )


def test_a_client_with_no_credit_is_refused(database: Database) -> None:
    invoice_id = _invoice(database, cents=1_000)
    with pytest.raises(RuleViolation, match="no unapplied money"):
        BillingRepository(database).apply_credit(
            actor="nour", client_code="NW-1", invoice_id=invoice_id
        )


def test_a_settled_invoice_is_refused(database: Database) -> None:
    _payment(database, suffix="g", cents=5_000)
    invoice_id = _invoice(database, cents=1_000)
    database.execute("UPDATE invoices SET paid_cents = 1000 WHERE id = ?", (invoice_id,))
    with pytest.raises(RuleViolation, match="owes nothing"):
        BillingRepository(database).apply_credit(
            actor="nour", client_code="NW-1", invoice_id=invoice_id
        )


def test_an_unknown_client_code_is_refused(database: Database) -> None:
    _payment(database, suffix="h", cents=5_000)
    invoice_id = _invoice(database, cents=1_000)
    with pytest.raises(NotFoundError):
        BillingRepository(database).apply_credit(
            actor="nour", client_code="ZZ-9", invoice_id=invoice_id
        )


def test_payment_apply_credit_reaches_the_service(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "lab.db")
    assert runner.invoke(main, ["--db", db_path, "db", "init"]).exit_code == 0
    result = runner.invoke(
        main,
        [
            "--db",
            db_path,
            "payment",
            "apply-credit",
            "--client",
            "NW-9",
            "--invoice",
            new_id("inv", clock=CLOCK, random_source=lambda _: b"\x03" * 10),
        ],
    )
    assert result.exit_code == 2
    assert "no such client" in result.output


def test_a_credit_refund_takes_the_oldest_money_first(database: Database) -> None:
    _payment(database, suffix="a", on="2026-06-01", cents=2_000)
    _payment(database, suffix="b", on="2026-07-01", cents=4_000)
    result = BillingRepository(database).refund_from_credit(
        actor="nour",
        client_code="NW-1",
        amount="30.00",
        method="bank_transfer",
        refunded_on="2026-07-10",
        reason="paid twice",
    )
    assert [row["reference"] for row in result["refunded"]] == ["PAY-a", "PAY-b"]
    assert result["amount_cents"] == 3_000
    assert result["credit_left_cents"] == 3_000


def test_a_refund_larger_than_the_credit_is_refused(database: Database) -> None:
    _payment(database, suffix="c", cents=1_000)
    with pytest.raises(RuleViolation, match="smaller than the refund"):
        BillingRepository(database).refund_from_credit(
            actor="nour",
            client_code="NW-1",
            amount="50.00",
            method="cash",
            refunded_on="2026-07-10",
            reason="asked for it back",
        )


def test_money_an_invoice_has_claimed_is_not_credit_to_refund(database: Database) -> None:
    payment_id = _payment(database, suffix="d", cents=5_000)
    invoice_id = _invoice(database, suffix="B", cents=5_000)
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, 5000, ?)
        """,
        (
            new_id("alq", clock=CLOCK, random_source=lambda _: b"\x0c" * 10),
            payment_id,
            invoice_id,
            NOW,
        ),
    )
    with pytest.raises(RuleViolation, match="smaller than the refund"):
        BillingRepository(database).refund_from_credit(
            actor="nour",
            client_code="NW-1",
            amount="10.00",
            method="cash",
            refunded_on="2026-07-10",
            reason="asked for it back",
        )
