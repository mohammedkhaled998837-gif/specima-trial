"""`report quote-concession` from the command line: the table, the file and the empty window.

The store test proves the arithmetic; these prove the office can read it - on screen, into a file it
can send, and as a plain sentence when nothing was quoted.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute("UPDATE clients SET code = 'QC-1', name = 'Quote Co' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until, net_cents, tax_rate_bp,
            tax_cents, total_cents, created_at, updated_at
        ) VALUES ('qte-1', 'Q-1', ?, 'sent', '2026-10-02', '2026-10-31', 2000, 0, 0, 2000, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO quote_lines (
            id, quote_id, position, method_analyte_id, description, quantity, unit_price_cents,
            amount_cents, price_source
        ) VALUES ('qtl-1', 'qte-1', 1, ?, 'Nitrate', 1, 2000, 2000, 'price_list')
        """,
        (METHOD_ANALYTE,),
    )
    return str(database.path)


def test_the_report_prints_the_concession(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-concession",
            "--from",
            "2026-10-01",
            "--to",
            "2026-10-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "QC-1" in result.output
    assert "500" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "concessions.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-concession",
            "--from",
            "2026-10-01",
            "--to",
            "2026-10-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,quotes,lines")


def test_a_window_without_quotes_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-concession",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no quote was issued" in result.output
