"""`report writeoff-pace` from the command line: the row, the file and the empty window."""

from __future__ import annotations

import json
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
    for suffix, at, cents in (
        ("a", "2025-03-20T09:00:00Z", 2000),
        ("b", "2026-03-20T09:00:00Z", 4000),
    ):
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
            ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-10', '2026-04-09',
                      9000, 0, 0, 9000, 0, ?, ?)
            """,
            (f"inv-wpc-{suffix}", f"INV-WPC{suffix}", CLIENT, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO audit_entries (
                id, at, actor, action, entity_type, entity_id, before_json, after_json
            ) VALUES (?, ?, 'nour', 'invoice.write_off', 'invoice', ?, ?, '{}')
            """,
            (
                f"aud-wpc-{suffix}",
                at,
                f"inv-wpc-{suffix}",
                json.dumps({"outstanding_cents": cents}),
            ),
        )
    return str(database.path)


def test_the_report_prints_the_change(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "writeoff-pace", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "100" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "writeoffs.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "writeoff-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,prior_month,invoices")


def test_a_window_without_write_offs_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "writeoff-pace", "--from", "2026-09-01", "--to", "2026-09-30"],
    )
    assert result.exit_code == 0, result.output
    assert "nothing was written off" in result.output
