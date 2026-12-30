"""`db check-books` from the command line: a clean book and a broken one."""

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
        VALUES ('inv-bkc-1', 'INV-BKC-1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                '2026-04-19', 1000, 1400, 140, 1140, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, quantity,
                                  unit_price_cents, amount_cents)
        VALUES ('inl-bkc-1', 'inv-bkc-1', 1, 'test', 'S-BKC1 nitrate', 1, 1000, 1000)
        """,
    )
    return str(database.path)


def test_a_clean_book_exits_zero(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "db", "check-books"])
    assert result.exit_code == 0, result.output
    assert "0 findings" in result.output


def test_the_json_answer_lists_every_check(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "--json", "db", "check-books"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["clean"] is True
    names = [entry["check"] for entry in payload["checks"]]
    assert len(names) == len(set(names))
    assert "credited against credit notes" in names


def test_a_wrong_total_is_reported_and_the_exit_says_so(database: Database, db_path: str) -> None:
    database.execute("UPDATE invoices SET total_cents = 1")
    result = CliRunner().invoke(main, ["--db", db_path, "db", "check-books"])
    assert result.exit_code == 1
    assert "INV-BKC-1" in result.output
