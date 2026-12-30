"""`report instrument-payback` from the command line: the row, the file and the quiet window."""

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
        VALUES ('ins-pbc-1', 'IC-5', 'Ion chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute("UPDATE methods SET instrument_id = 'ins-pbc-1' WHERE id = ?", (METHOD,))
    database.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, reason, cost_cents,
                                           vendor, created_at)
        VALUES ('mnt-pbc-1', 'ins-pbc-1', '2026-03-02', 'service', 2000, 'Agilent', ?)
        """,
        (NOW,),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-pbc-1', 'S-PBC1', ?, 'groundwater', '2026-03-02T07:00:00Z', 'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-pbc-1', 'smp-pbc-1', ?, 'released', '2026-03-02T07:00:00Z',
                  '2026-03-04T07:00:00Z', 8000, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-pbc-1', 'INV-PBC1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                  '2026-04-19', 8000, 0, 0, 8000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-pbc-1', 'inv-pbc-1', 1, 'test', 'Nitrate', 'tst-pbc-1', 1, 8000, 8000)
        """
    )
    return str(database.path)


def test_the_report_prints_the_machine(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-payback",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-5" in result.output
    assert "6000" in result.output


def test_the_report_writes_the_instruments_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "payback.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-payback",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("instrument,name,tests")


def test_a_window_without_work_still_names_the_machine(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-payback",
            "--from",
            "2026-07-01",
            "--to",
            "2026-07-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-5" in result.output
