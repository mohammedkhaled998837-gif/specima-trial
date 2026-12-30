"""`report quote-price-gap` from the command line: the row, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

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
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until, net_cents, tax_rate_bp,
            tax_cents, total_cents, created_at, updated_at
        ) VALUES ('qte-pgc-1', 'Q-PGC1', ?, 'accepted', '2026-03-01', '2026-03-31', 8000, 0, 0,
                  8000, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at,
            quote_id
        ) VALUES ('inv-pgc-1', 'INV-PGC1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-10',
                  '2026-04-09', 7000, 0, 0, 7000, 0, ?, ?, 'qte-pgc-1')
        """,
        (CLIENT, NOW, NOW),
    )
    return str(database.path)


def test_the_report_prints_the_gap(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-price-gap",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "-1000" in result.output


def test_the_report_writes_the_clients_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "gap.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-price-gap",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,quotes")


def test_a_window_without_billed_quotes_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "quote-price-gap",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no quote was billed" in result.output
