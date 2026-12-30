"""`quote explain` from the command line: the sections, the JSON and the unknown number."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO quotes (id, number, client_id, status, issue_date, valid_until, net_cents,
                            tax_rate_bp, tax_cents, total_cents, created_at, updated_at)
        VALUES ('quo-xpc-1', 'Q-XPC-1', ?, 'sent', '2026-03-01', '2026-03-31', 3300, 1400, 462,
                3762, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO quote_lines (id, quote_id, position, method_analyte_id, description, quantity,
                                unit_price_cents, amount_cents, price_source)
        VALUES ('qln-xpc-1', 'quo-xpc-1', 1, ?, 'nitrate by IC', 1, 3300, 3300, 'catalog')
        """,
        (METHOD_ANALYTE,),
    )
    return str(database.path)


def test_the_explanation_prints_every_section(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "quote", "explain", "Q-XPC-1"])
    assert result.exit_code == 0, result.output
    assert "quoted" in result.output
    assert "no invoice yet" in result.output
    assert "3762 cents" in result.output


def test_the_json_answer_carries_the_same_figures(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "--json", "quote", "explain", "Q-XPC-1"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total_cents"] == 3762
    assert payload["lines"][0]["price_source"] == "catalog"


def test_an_unknown_number_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "quote", "explain", "Q-NOPE"])
    assert result.exit_code == 2
    assert "no such quote" in result.output
