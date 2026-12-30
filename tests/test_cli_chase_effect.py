"""The chase-effect command answers on screen and in a file."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from specima.cli.main import main
from specima.store.db import Database


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_the_chase_report_answers_on_screen(database: Database) -> None:
    result = _run(database, "report", "chase-effect", "--from", "2026-10-01", "--to", "2026-10-31")
    assert result.exit_code == 0
    assert "nothing was chased" in result.output


def test_the_chase_report_writes_a_file(database: Database, tmp_path: Path) -> None:
    target = tmp_path / "chase.csv"
    result = _run(
        database,
        "report",
        "chase-effect",
        "--from",
        "2026-10-01",
        "--to",
        "2026-10-31",
        "--out",
        str(target),
    )
    assert result.exit_code == 0
    assert target.exists()
