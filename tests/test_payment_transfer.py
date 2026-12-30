"""Moving money to the client it belongs to, and reading the credit that is left.

Two rules carry the transfer: the row keeps its reference and date, and only money nothing has
claimed can move. The credit report is the same money read from the other side - what each client
is holding with us on a day.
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
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.money_reports import client_credit
from specima.store.payment_ledger import transfer_payment, unapplied_payments

START = datetime(2026, 6, 10, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
NORTH = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
SOUTH = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x02" * n)
NOW = format_instant(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    for ident, code, name in ((NORTH, "NW-1", "Northline"), (SOUTH, "ST-1", "Southbay")):
        handle.execute(
            """
            INSERT INTO clients (id, code, name, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (ident, code, name, NOW, NOW),
        )
    yield handle
    handle.close()


def _payment(
    database: Database, *, suffix: str = "A", client_id: str = NORTH, cents: int = 5_000
) -> str:
    ident = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, '2026-06-01', ?, 'bank_transfer', 'received', ?)
        """,
        (ident, f"PAY-{suffix}", client_id, cents, NOW),
    )
    return ident


def _invoice(database: Database, *, suffix: str = "A", cents: int = 5_000) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-05-01', '2026-05-31', 'issued', '2026-05-31', '2026-06-30',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", NORTH, cents, cents, NOW, NOW),
    )
    return ident


def test_a_transfer_moves_the_payment_and_keeps_its_reference(database: Database) -> None:
    payment_id = _payment(database, cents=7_500)
    moved = transfer_payment(
        database,
        actor="nour",
        payment_id=payment_id,
        to_client_code="ST-1",
        reason="the transfer came from Southbay's account",
    )
    assert moved["from_client"] == "NW-1"
    assert moved["to_client"] == "ST-1"
    assert moved["reference"] == "PAY-A"
    assert [row["client"] for row in unapplied_payments(database)] == ["ST-1"]


def test_applied_money_cannot_change_hands(database: Database) -> None:
    payment_id = _payment(database, cents=5_000)
    invoice_id = _invoice(database)
    database.execute(
        """
        INSERT INTO payment_allocations (
            id, payment_id, invoice_id, amount_cents, created_at
        ) VALUES (?, ?, ?, 1000, ?)
        """,
        (
            new_id("alq", clock=CLOCK, random_source=lambda _: b"\x07" * 10),
            payment_id,
            invoice_id,
            NOW,
        ),
    )
    with pytest.raises(RuleViolation, match="applied cannot change hands"):
        transfer_payment(
            database,
            actor="nour",
            payment_id=payment_id,
            to_client_code="ST-1",
            reason="wrong account",
        )


def test_a_transfer_to_the_same_client_is_refused(database: Database) -> None:
    payment_id = _payment(database)
    with pytest.raises(RuleViolation, match="already belongs"):
        transfer_payment(
            database,
            actor="nour",
            payment_id=payment_id,
            to_client_code="NW-1",
            reason="nothing to do",
        )


def test_an_unknown_client_code_is_refused(database: Database) -> None:
    payment_id = _payment(database)
    with pytest.raises(NotFoundError):
        transfer_payment(
            database,
            actor="nour",
            payment_id=payment_id,
            to_client_code="ZZ-9",
            reason="typo",
        )


def test_the_credit_report_names_who_is_holding_money(database: Database) -> None:
    _payment(database, suffix="A", cents=5_000)
    _payment(database, suffix="B", client_id=SOUTH, cents=9_000)
    rows = client_credit(database, at="2026-06-10")
    assert [(row["client"], row["credit_cents"]) for row in rows] == [
        ("ST-1", 9_000),
        ("NW-1", 5_000),
    ]


def test_an_applied_payment_is_not_credit(database: Database) -> None:
    payment_id = _payment(database, cents=5_000)
    invoice_id = _invoice(database)
    database.execute(
        """
        INSERT INTO payment_allocations (
            id, payment_id, invoice_id, amount_cents, created_at
        ) VALUES (?, ?, ?, 5000, ?)
        """,
        (
            new_id("alq", clock=CLOCK, random_source=lambda _: b"\x08" * 10),
            payment_id,
            invoice_id,
            NOW,
        ),
    )
    assert client_credit(database, at="2026-06-10") == []


def test_credit_is_read_as_of_the_day_it_is_asked_for(database: Database) -> None:
    _payment(database, cents=5_000)
    assert client_credit(database, at="2026-05-31") == []


def test_payment_transfer_reaches_the_service(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "lab.db")
    assert runner.invoke(main, ["--db", db_path, "db", "init"]).exit_code == 0
    result = runner.invoke(
        main,
        [
            "--db",
            db_path,
            "payment",
            "transfer",
            "pay_not_a_real_id",
            "--to-client",
            "NW-1",
            "--reason",
            "wrong account",
        ],
    )
    assert result.exit_code == 2
    assert "no such payment" in result.output


def test_report_client_credit_runs_on_an_empty_database(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "lab.db")
    assert runner.invoke(main, ["--db", db_path, "db", "init"]).exit_code == 0
    result = runner.invoke(main, ["--db", db_path, "report", "client-credit", "--at", "2026-06-10"])
    assert result.exit_code == 0, result.output
    assert "no client is holding credit" in result.output
