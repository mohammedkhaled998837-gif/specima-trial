"""`report effort-share` from the command line: the rows, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)
OTHER = "clt-esc"


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, 'SH-2', ?, ?, ?)",
        (OTHER, "Sharq Chemicals", NOW, NOW),
    )
    for client, suffix, cents in ((CLIENT, "1", 1000), (OTHER, "2", 9000)):
        database.execute(
            """
            INSERT INTO samples (
                id, code, client_id, matrix, collected_at, status, created_at, updated_at
            ) VALUES (?, ?, ?, 'groundwater', '2026-03-05T08:00:00Z', 'released', ?, ?)
            """,
            (f"smp-esc-{suffix}", f"S-ESC{suffix}", client, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO sample_tests (
                id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
            ) VALUES (?, ?, ?, 'released', '2026-03-05T08:00:00Z', '2026-03-07T08:00:00Z', ?, 0)
            """,
            (f"tst-esc-{suffix}", f"smp-esc-{suffix}", METHOD_ANALYTE, cents),
        )
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
            ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20', '2026-04-19',
                      ?, 0, 0, ?, 0, ?, ?)
            """,
            (f"inv-esc-{suffix}", f"INV-ESC{suffix}", client, cents, cents, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, sample_test_id, quantity,
                unit_price_cents, amount_cents
            ) VALUES (?, ?, 1, 'test', 'Nitrate', ?, 1, ?, ?)
            """,
            (f"inl-esc-{suffix}", f"inv-esc-{suffix}", f"tst-esc-{suffix}", cents, cents),
        )
    return str(database.path)


def test_the_report_prints_both_clients(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "effort-share", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "SH-2" in result.output
    assert "-4000" in result.output


def test_the_report_writes_the_clients_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "effort.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "effort-share",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,tests")


def test_a_window_without_work_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "effort-share", "--from", "2026-09-01", "--to", "2026-09-30"],
    )
    assert result.exit_code == 0, result.output
    assert "no work was ordered" in result.output
