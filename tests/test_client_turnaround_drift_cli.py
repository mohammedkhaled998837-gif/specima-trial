"""`report client-turnaround-drift` from the command line: the clients, the file and the window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    for index, (received, verified) in enumerate(
        [("2026-03-01", "2026-03-03"), ("2026-02-01", "2026-02-02")], start=1
    ):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, 'soil', ?, ?, 'verified', ?, ?)
            """,
            (
                f"smp-ctdc-{index}",
                f"S-CTDC{index}",
                CLIENT,
                f"{received}T07:00:00Z",
                f"{received}T09:00:00Z",
                f"{received}T09:00:00Z",
                f"{received}T09:00:00Z",
            ),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'resulted', ?, ?, 3300, 0)
            """,
            (
                f"tst-ctdc-{index}",
                f"smp-ctdc-{index}",
                METHOD_ANALYTE,
                f"{received}T09:00:00Z",
                f"{verified}T09:00:00Z",
            ),
        )
        database.execute(
            """
            INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                                 entered_by, status, verified_at, verified_by)
            VALUES (?, ?, '1.0', 'none', 1, ?, 'hala', 'verified', ?, 'omar')
            """,
            (
                f"res-ctdc-{index}",
                f"tst-ctdc-{index}",
                f"{verified}T09:00:00Z",
                f"{verified}T10:00:00Z",
            ),
        )
    return str(database.path)


def test_the_report_names_the_client(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-turnaround-drift",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "samples checked 1 across 1 clients" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "turnaround.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-turnaround-drift",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-turnaround-drift",
            "--from",
            "2027-05-01",
            "--to",
            "2027-05-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no result was checked in this window" in result.output
