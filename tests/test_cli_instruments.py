"""The instrument lifecycle through the command line.

The store-level tests cover the rules; these cover what an operator types: an
instrument registered, calibrated, taken out for maintenance, brought back, and
read back through `show`, `history`, `list` and `due`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima.cli.main import main


def _run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def test_an_instrument_lifecycle_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0

    added = _run(
        runner,
        db_path,
        "--json",
        "instrument",
        "add",
        "--code",
        "IC-1",
        "--name",
        "Ion chromatograph",
    )
    assert added.exit_code == 0, added.output
    assert json.loads(added.stdout)["code"] == "IC-1"

    calibrated = _run(
        runner,
        db_path,
        "--json",
        "instrument",
        "calibrate",
        "--code",
        "IC-1",
        "--on",
        "2026-03-01",
        "--due",
        "2026-09-01",
    )
    assert calibrated.exit_code == 0, calibrated.output
    assert json.loads(calibrated.stdout)["calibration_due_on"] == "2026-09-01"

    maintained = _run(
        runner,
        db_path,
        "--json",
        "instrument",
        "maintenance",
        "--code",
        "IC-1",
        "--reason",
        "lamp failure",
        "--note",
        "replacement ordered",
    )
    assert maintained.exit_code == 0, maintained.output
    assert json.loads(maintained.stdout)["status"] == "maintenance"

    serviced = _run(runner, db_path, "--json", "instrument", "service", "--code", "IC-1")
    assert serviced.exit_code == 0, serviced.output
    assert json.loads(serviced.stdout)["status"] == "active"

    shown = _run(runner, db_path, "instrument", "show", "IC-1")
    assert shown.exit_code == 0, shown.output
    assert "IC-1" in shown.output

    listed = _run(runner, db_path, "--json", "instrument", "list", "--status", "active")
    assert listed.exit_code == 0, listed.output
    assert [row["code"] for row in json.loads(listed.stdout)] == ["IC-1"]

    history = _run(runner, db_path, "--json", "instrument", "history", "IC-1")
    assert history.exit_code == 0, history.output
    actions = [entry["action"] for entry in json.loads(history.stdout)]
    assert "instrument.calibrate" in actions
    assert "instrument.maintenance" in actions
    assert "instrument.service" in actions


def test_the_due_report_lists_a_lapsed_calibration(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    assert (
        _run(
            runner,
            db_path,
            "instrument",
            "add",
            "--code",
            "IC-1",
            "--name",
            "Ion chromatograph",
        ).exit_code
        == 0
    )
    assert (
        _run(
            runner,
            db_path,
            "instrument",
            "calibrate",
            "--code",
            "IC-1",
            "--on",
            "2025-01-01",
            "--due",
            "2025-07-01",
        ).exit_code
        == 0
    )
    due = _run(
        runner, db_path, "--json", "instrument", "due", "--on", "2026-03-01", "--within", "30"
    )
    assert due.exit_code == 0, due.output
    assert [row["code"] for row in json.loads(due.stdout)] == ["IC-1"]


def test_an_unknown_instrument_is_refused_by_every_command(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    for args in (
        ("instrument", "show", "NOPE"),
        ("instrument", "service", "--code", "NOPE"),
        ("instrument", "calibrate", "--code", "NOPE", "--on", "2026-03-01", "--due", "2026-09-01"),
    ):
        refused = _run(runner, db_path, *args)
        assert refused.exit_code != 0, args
        assert "no such instrument" in refused.output


def test_calibrating_with_a_future_day_is_refused(runner: CliRunner, tmp_path: Path) -> None:
    """The certificate's own day is checked against the clock, not just the due date."""
    db_path = tmp_path / "lab.db"
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    assert (
        runner.invoke(
            main, ["--db", str(db_path), "instrument", "add", "--code", "IC1", "--name", "IC 1"]
        ).exit_code
        == 0
    )
    refused = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "instrument",
            "calibrate",
            "--code",
            "IC1",
            "--on",
            "2099-01-01",
            "--due",
            "2099-06-01",
        ],
    )
    assert refused.exit_code != 0
    assert "cannot be performed in the future" in refused.output


def test_maintenance_windows_are_recorded_from_the_command_line(
    runner: CliRunner, tmp_path: Path
) -> None:
    """The cost of keeping an instrument working is recorded when it goes out of service."""
    db_path = tmp_path / "lab.db"
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    assert (
        runner.invoke(
            main, ["--db", str(db_path), "instrument", "add", "--code", "IC1", "--name", "IC 1"]
        ).exit_code
        == 0
    )
    out = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "instrument",
            "maintenance",
            "--code",
            "IC1",
            "--reason",
            "lamp replaced",
            "--cost",
            "250.00",
            "--vendor",
            "Metrohm",
        ],
    )
    assert out.exit_code == 0, out.output
    back = runner.invoke(main, ["--db", str(db_path), "instrument", "service", "--code", "IC1"])
    assert back.exit_code == 0, back.output
    too_expensive = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "instrument",
            "maintenance",
            "--code",
            "IC1",
            "--reason",
            "again",
            "--cost",
            "-1.00",
        ],
    )
    assert too_expensive.exit_code == 2


def test_the_maintenance_report_totals_the_cost(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    assert (
        runner.invoke(
            main, ["--db", str(db_path), "instrument", "add", "--code", "IC1", "--name", "IC 1"]
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            main,
            [
                "--db",
                str(db_path),
                "instrument",
                "maintenance",
                "--code",
                "IC1",
                "--reason",
                "lamp",
                "--cost",
                "120.00",
            ],
        ).exit_code
        == 0
    )
    listed = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "--json",
            "report",
            "maintenance",
            "--from",
            "2020-01-01",
            "--to",
            "2030-01-01",
        ],
    )
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert rows[0]["instrument"] == "IC1"
    assert rows[0]["cost_cents"] == 12000
    assert rows[0]["open_windows"] == 1
    handover = tmp_path / "upkeep.csv"
    written = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "report",
            "maintenance",
            "--from",
            "2020-01-01",
            "--to",
            "2030-01-01",
            "--out",
            str(handover),
        ],
    )
    assert written.exit_code == 0, written.output
    assert handover.read_text(encoding="utf-8").splitlines()[0].startswith("instrument,name")


def test_the_maintenance_windows_of_one_instrument_are_listed(
    runner: CliRunner, tmp_path: Path
) -> None:
    """Recording a window without a way to read it back leaves the cost in the database."""
    db_path = tmp_path / "lab.db"
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    assert (
        runner.invoke(
            main, ["--db", str(db_path), "instrument", "add", "--code", "IC1", "--name", "IC 1"]
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            main,
            [
                "--db",
                str(db_path),
                "instrument",
                "maintenance",
                "--code",
                "IC1",
                "--reason",
                "lamp",
                "--cost",
                "80.00",
                "--vendor",
                "Metrohm",
            ],
        ).exit_code
        == 0
    )
    listed = runner.invoke(
        main, ["--db", str(db_path), "--json", "instrument", "windows", "--code", "IC1"]
    )
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert len(rows) == 1
    assert rows[0]["reason"] == "lamp"
    assert rows[0]["cost_cents"] == 8000
    assert rows[0]["vendor"] == "Metrohm"
    assert rows[0]["ended_on"] is None
    empty = runner.invoke(
        main, ["--db", str(db_path), "--json", "instrument", "windows", "--code", "IC1"]
    )
    assert empty.exit_code == 0
