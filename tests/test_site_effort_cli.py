"""`report site-effort` from the command line: the rows, the file and the empty window."""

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
    for suffix, code, cents in (("1", "BH-1", 9000), ("2", "WW-2", 1000)):
        site = f"sit-sec-{suffix}"
        database.execute(
            """
            INSERT INTO sites (id, client_id, code, name, matrix, created_at)
            VALUES (?, ?, ?, ?, 'groundwater', ?)
            """,
            (site, CLIENT, code, f"{code} site", NOW),
        )
        database.execute(
            """
            INSERT INTO samples (
                id, code, client_id, site_id, matrix, collected_at, received_at, status,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'groundwater', '2026-03-02T07:00:00Z', '2026-03-02T09:00:00Z',
                      'released', ?, ?)
            """,
            (f"smp-sec-{suffix}", f"S-SEC{suffix}", CLIENT, site, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO sample_tests (
                id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
            ) VALUES (?, ?, ?, 'released', '2026-03-02T09:00:00Z', '2026-03-05T09:00:00Z', ?, 0)
            """,
            (f"tst-sec-{suffix}", f"smp-sec-{suffix}", METHOD_ANALYTE, cents),
        )
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
            ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20', '2026-04-19',
                      ?, 0, 0, ?, 0, ?, ?)
            """,
            (f"inv-sec-{suffix}", f"INV-SEC{suffix}", CLIENT, cents, cents, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, sample_test_id, quantity,
                unit_price_cents, amount_cents
            ) VALUES (?, ?, 1, 'test', 'Nitrate', ?, 1, ?, ?)
            """,
            (f"inl-sec-{suffix}", f"inv-sec-{suffix}", f"tst-sec-{suffix}", cents, cents),
        )
    return str(database.path)


def test_the_report_prints_the_sites(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "site-effort", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "WW-2" in result.output
    assert "-4000" in result.output


def test_the_report_writes_the_sites_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "sites.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "site-effort",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,site,name,samples")


def test_a_window_without_intake_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "site-effort", "--from", "2026-09-01", "--to", "2026-09-30"],
    )
    assert result.exit_code == 0, result.output
    assert "no site sent anything" in result.output
