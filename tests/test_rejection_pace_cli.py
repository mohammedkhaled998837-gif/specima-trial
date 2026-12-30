"""`report rejection-pace` from the command line: the row, the file and the empty window."""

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
    for suffix, collected, cents in (
        ("a", "2025-03-05T08:00:00Z", 2000),
        ("b", "2026-03-05T08:00:00Z", 2500),
    ):
        database.execute(
            """
            INSERT INTO samples (
                id, code, client_id, matrix, collected_at, status, created_at, updated_at
            ) VALUES (?, ?, ?, 'groundwater', ?, 'rejected', ?, ?)
            """,
            (f"smp-rpc-{suffix}", f"S-RPC{suffix}", CLIENT, collected, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO sample_tests (
                id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
            ) VALUES (?, ?, ?, 'ordered', ?, ?, ?, 0)
            """,
            (f"tst-rpc-{suffix}", f"smp-rpc-{suffix}", METHOD_ANALYTE, collected, collected, cents),
        )
    return str(database.path)


def test_the_report_prints_the_change(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "rejection-pace", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "2500" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "rejections.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "rejection-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,prior_month,rejected_samples")


def test_a_window_without_samples_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "rejection-pace", "--from", "2026-09-01", "--to", "2026-09-30"],
    )
    assert result.exit_code == 0, result.output
    assert "nothing was rejected" in result.output
