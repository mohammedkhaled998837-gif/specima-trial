"""`report stale-drafts` from the command line: the documents, the file and the clean day."""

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
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-sdc-1', 'INV-SDC-1', ?, '2026-01-01', '2026-01-31', 'draft', '2026-01-20',
                '2026-02-19', 4000, 0, 0, 4000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    return str(database.path)


def test_the_report_prints_the_stale_draft(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "stale-drafts", "--at", "2026-03-14"]
    )
    assert result.exit_code == 0, result.output
    assert "INV-SDC-1" in result.output
    assert "53" in result.output


def test_the_age_option_narrows_the_list(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "stale-drafts", "--at", "2026-03-14", "--days", "90"]
    )
    assert result.exit_code == 0, result.output
    assert "no draft or quote has been open that long" in result.output


def test_the_report_writes_the_documents_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "drafts.csv"
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "stale-drafts", "--at", "2026-03-14", "--out", str(target)],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("kind,number,client")
