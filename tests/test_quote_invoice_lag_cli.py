"""`report quote-invoice-lag` from the command line: the rows, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.quote_state import accept_quote
from specima.store.quotes import QuoteRepository

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until, net_cents, tax_rate_bp,
            tax_cents, total_cents, created_at, updated_at
        ) VALUES ('qte-qil-1', 'Q-LAG', ?, 'sent', '2026-02-01', '2026-03-01', 4000, 0, 0, 4000,
                  ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO quote_lines (
            id, quote_id, position, method_analyte_id, description, quantity, unit_price_cents,
            amount_cents, price_source
        ) VALUES ('qtl-qil-1', 'qte-qil-1', 1, ?, 'Nitrate', 1, 4000, 4000, 'price_list')
        """,
        (METHOD_ANALYTE,),
    )
    accept_quote(QuoteRepository(database), actor="nour", quote_id="qte-qil-1")
    return str(database.path)


def test_the_report_prints_the_accepted_quote(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-invoice-lag",
            "--from",
            "2026-01-01",
            "--to",
            "2026-12-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Q-LAG" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "lag.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-invoice-lag",
            "--from",
            "2026-01-01",
            "--to",
            "2026-12-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("quote,client,name,accepted_on")


def test_a_window_without_answers_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-invoice-lag",
            "--from",
            "2025-01-01",
            "--to",
            "2025-12-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no quote was accepted" in result.output
