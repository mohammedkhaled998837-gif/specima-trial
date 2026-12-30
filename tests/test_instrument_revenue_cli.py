"""`report instrument-revenue` from the command line: the row, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-irc-1', 'IC-7', 'Ion chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute("UPDATE methods SET instrument_id = 'ins-irc-1' WHERE id = ?", (METHOD,))
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-irc-1', 'S-IRC1', ?, 'groundwater', '2026-02-01T08:00:00Z', 'released',
                  ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-irc-1', 'smp-irc-1', ?, 'released', '2026-02-01T08:00:00Z',
                  '2026-02-10T08:00:00Z', 4200, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-irc-1', 'INV-IRC1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-20',
                  '2026-03-22', 4200, 0, 0, 4200, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-irc-1', 'inv-irc-1', 1, 'test', 'Nitrate', 'tst-irc-1', 1, 4200, 4200)
        """
    )
    return str(database.path)


def test_the_report_prints_the_instrument(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-revenue",
            "--from",
            "2026-01-01",
            "--to",
            "2026-12-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-7" in result.output
    assert "4200" in result.output


def test_the_report_writes_the_instruments_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "instruments.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-revenue",
            "--from",
            "2026-01-01",
            "--to",
            "2026-12-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("instrument,name,year")


def test_a_window_without_work_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-revenue",
            "--from",
            "2026-09-01",
            "--to",
            "2026-09-30",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no instrument earned anything" in result.output
