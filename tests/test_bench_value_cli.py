"""`report bench-value` from the command line: the row, the file and the empty window."""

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
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-bvc-1', 'S-BVC1', ?, 'groundwater', '2026-03-01T07:00:00Z', 'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-bvc-1', 'smp-bvc-1', ?, 'released', '2026-03-02T07:00:00Z',
                  '2026-03-02T09:00:00Z', 6000, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO results (
            id, sample_test_id, value, qualifier, entered_at, entered_by, status, verified_at,
            verified_by
        ) VALUES ('res-bvc-1', 'tst-bvc-1', '7.4', 'none', '2026-03-02T07:00:00Z', 'hala',
                  'released', '2026-03-02T08:00:00Z', 'nour')
        """
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-bvc-1', 'INV-BVC1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                  '2026-04-19', 6000, 0, 0, 6000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-bvc-1', 'inv-bvc-1', 1, 'test', 'Nitrate', 'tst-bvc-1', 1, 6000, 6000)
        """
    )
    return str(database.path)


def test_the_report_prints_the_hour(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "bench-value",
            "--from",
            "2026-03-01T00:00:00Z",
            "--to",
            "2026-03-31T23:59:59Z",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-NO3" in result.output
    assert "6000" in result.output


def test_the_report_writes_the_methods_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "bench.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "bench-value",
            "--from",
            "2026-03-01T00:00:00Z",
            "--to",
            "2026-03-31T23:59:59Z",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("method,name,tests")


def test_a_window_without_billing_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "bench-value",
            "--from",
            "2026-06-01T00:00:00Z",
            "--to",
            "2026-06-30T23:59:59Z",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "nothing was billed" in result.output
