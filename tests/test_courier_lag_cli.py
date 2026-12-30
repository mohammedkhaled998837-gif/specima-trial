"""`report courier-lag` from the command line: the hand-overs, the file and the horizon."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    for index, (day, counterparty) in enumerate(
        [("2026-03-02", "Delta Couriers"), ("2026-03-06", "Site van")], start=1
    ):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, 'soil', '2026-03-01T07:00:00Z', ?, 'received',
                    '2026-03-01T07:00:00Z', '2026-03-01T07:00:00Z')
            """,
            (f"smp-clc-{index}", f"S-CLC{index}", CLIENT, f"{day}T09:00:00Z"),
        )
        database.execute(
            """
            INSERT INTO custody_events (id, sample_id, at, actor, action, counterparty, note)
            VALUES (?, ?, ?, 'nour', 'received', ?, NULL)
            """,
            (f"cst-clc-{index}", f"smp-clc-{index}", f"{day}T09:00:00Z", counterparty),
        )
    return str(database.path)


def test_the_report_names_the_hand_overs(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "courier-lag", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "Site van" in result.output
    assert "Delta Couriers" in result.output
    assert "1 hand-overs past the horizon" in result.output


def test_the_horizon_moves_the_late_count(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "courier-lag",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--horizon-days",
            "10",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "0 hand-overs past the horizon" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "couriers.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "courier-lag",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Delta Couriers" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "courier-lag", "--from", "2027-01-01", "--to", "2027-01-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no receipt was signed in this window" in result.output
