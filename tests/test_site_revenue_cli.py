"""`report site-revenue` from the command line: the sites, the file and the empty window."""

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
    database.execute("UPDATE clients SET code = 'SR-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO sites (id, client_id, code, name, matrix, created_at)
        VALUES ('sit-sr-1', ?, 'BH-1', 'Borehole 1', 'groundwater', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, site_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-sr-1', 'S-SR1', ?, 'sit-sr-1', 'groundwater', '2026-02-01T08:00:00Z',
                  'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-sr-1', 'smp-sr-1', ?, 'released', '2026-02-01T08:00:00Z',
                  '2026-02-10T08:00:00Z', 3000, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-sr-1', 'INV-SR1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-20',
                  '2026-03-22', 3000, 0, 0, 3000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-sr-1', 'inv-sr-1', 1, 'test', 'Nitrate', 'tst-sr-1', 1, 3000, 3000)
        """
    )
    return str(database.path)


def test_the_report_prints_the_site(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "site-revenue", "--from", "2026-01-01", "--to", "2026-12-31"],
    )
    assert result.exit_code == 0, result.output
    assert "BH-1" in result.output
    assert "3000" in result.output


def test_the_report_writes_the_sites_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "sites.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "site-revenue",
            "--from",
            "2026-01-01",
            "--to",
            "2026-12-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,site,site_name")


def test_a_window_without_billing_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "site-revenue", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no site was billed" in result.output
