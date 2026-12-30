"""`report aliquot-gap` from the command line: the unused parts, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    stamp = "2026-03-10T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('s-agc-1', 'S-AGC1', ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (CLIENT, stamp, stamp, stamp, stamp),
    )
    database.execute(
        """
        INSERT INTO sample_aliquots (id, sample_id, label, volume_ml, created_at, created_by)
        VALUES ('al-agc-1', 's-agc-1', 'A-1', '50', '2026-03-10T09:00:00Z', 'hala')
        """
    )
    return str(database.path)


def test_the_report_prints_the_unused_parts(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "aliquot-gap", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "unused" in result.output


def test_the_report_writes_the_clients_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "unused.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "aliquot-gap",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,aliquots")


def test_a_window_with_no_split_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "aliquot-gap", "--from", "2026-11-01", "--to", "2026-11-30"],
    )
    assert result.exit_code == 0, result.output
    assert "no sample was split into aliquots in this window" in result.output
