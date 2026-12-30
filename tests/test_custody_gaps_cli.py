"""`report custody-gaps` from the command line: the samples, the file and the clean window."""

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
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-cgc-1', 'S-CGC1', ?, 'soil', '2026-03-14T07:00:00Z', 'released',
                '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
        """,
        (CLIENT,),
    )
    return str(database.path)


def test_the_report_prints_the_gap(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "custody-gaps", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "S-CGC1" in result.output
    assert "no custody entry" in result.output


def test_the_report_writes_the_samples_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "gaps.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "custody-gaps",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("sample,client,collected_at")


def test_a_clean_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "custody-gaps", "--from", "2026-05-01", "--to", "2026-05-31"],
    )
    assert result.exit_code == 0, result.output
    assert "every sample in this window has a receipt" in result.output
