"""`report client-price-drift` from the command line: the change, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-cpd', 'INV-CPD', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-10',
                  '2026-04-09', 3000, 0, 0, 3000, 0, '2026-03-10T00:00:00Z',
                  '2026-03-10T00:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, quantity, unit_price_cents, amount_cents
        ) VALUES ('inl-cpd', 'inv-cpd', 1, 'test', 'Nitrate', 1, 3000, 3000)
        """
    )
    return str(database.path)


def test_the_report_prints_the_change(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-price-drift",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "change_cents" in result.output


def test_the_report_writes_the_clients_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "drift.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-price-drift",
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


def test_a_window_with_no_billing_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-price-drift",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no client was billed in this window" in result.output
