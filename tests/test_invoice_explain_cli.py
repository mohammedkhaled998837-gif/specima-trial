"""`invoice explain` from the command line: the sections, the JSON and the unknown number."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-xpc-1', 'INV-XPC-1', ?, '2026-03-01', '2026-03-31', 'part_paid', '2026-03-20',
                '2026-04-19', 9000, 1400, 1260, 10260, 2000, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, quantity,
                                  unit_price_cents, amount_cents)
        VALUES ('inl-xpc-1', 'inv-xpc-1', 1, 'test', 'S-XPC1 nitrate', 1, 9000, 9000)
        """,
    )
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES ('pay-xpc-1', 'R-XPC-1', ?, '2026-03-28', 2000, 'card', 'allocated', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES ('pal-xpc-1', 'pay-xpc-1', 'inv-xpc-1', 2000, ?)
        """,
        (NOW,),
    )
    return str(database.path)


def test_the_explanation_prints_every_section(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "invoice", "explain", "INV-XPC-1"])
    assert result.exit_code == 0, result.output
    assert "charged" in result.output
    assert "credited" in result.output
    assert "paid" in result.output
    assert "outstanding 8260 cents" in result.output
    assert "R-XPC-1" in result.output


def test_the_json_answer_carries_the_same_figures(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "--json", "invoice", "explain", "INV-XPC-1"]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total_cents"] == 10260
    assert payload["outstanding_cents"] == 8260


def test_an_unknown_number_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "invoice", "explain", "INV-NOPE"])
    assert result.exit_code == 2
    assert "no such invoice" in result.output
