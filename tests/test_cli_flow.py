"""The bench end to end through the command line."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)


def _identifier(prefix: str, byte: bytes) -> str:
    return new_id(prefix, clock=CLOCK, random_source=lambda n: byte * n)


METHOD = _identifier("mth", b"\x01")
METHOD_ANALYTE = _identifier("mta", b"\x02")
QC_MATERIAL = _identifier("qcm", b"\x03")


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _seed_catalog(db_path: Path) -> None:
    database = Database(db_path, CLOCK).open()
    now = format_instant(START)
    database.execute(
        "INSERT INTO analytes (id, code, name, default_unit, created_at) VALUES (?, ?, ?, ?, ?)",
        (_identifier("ana", b"\x04"), "NO3", "Nitrate", "mg/L", now),
    )
    database.execute(
        "INSERT INTO methods (id, code, name, technique, created_at) VALUES (?, ?, ?, ?, ?)",
        (METHOD, "IC-NO3", "Nitrate by ion chromatography", "IC", now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (METHOD_ANALYTE, METHOD, _identifier("ana", b"\x04"), "mg/L", "0.5", "0.5", 48, 2500, now),
    )
    database.execute(
        """
        INSERT INTO qc_materials (id, code, lot, level, method_id, expiry_on, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (QC_MATERIAL, "QC-NORM", "L-77", "normal", METHOD, "2026-12-31", now),
    )
    database.execute(
        """
        INSERT INTO control_limits (
            id, qc_material_id, method_analyte_id, mean_value, sd_value, effective_from, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _identifier("ctl", b"\x05"),
            QC_MATERIAL,
            METHOD_ANALYTE,
            "10.0",
            "1.0",
            "2026-01-01",
            now,
        ),
    )
    database.close()


def _run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


def test_the_bench_flow_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    assert (
        _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline").exit_code
        == 0
    )
    registered = _run(
        runner,
        db_path,
        "sample",
        "register",
        "--client",
        "NW-1",
        "--code",
        "NW-0001",
        "--matrix",
        "groundwater",
        "--collected-at",
        "2026-03-14T07:00:00Z",
        "--json",
    )
    assert registered.exit_code == 0, registered.output

    ordered = _run(
        runner, db_path, "--json", "test", "order", "NW-0001", "--method-analyte", METHOD_ANALYTE
    )
    assert ordered.exit_code == 0, ordered.output
    test_id = json.loads(ordered.stdout)["id"]
    assert json.loads(ordered.stdout)["due_at"] == "2026-03-16T07:00:00Z"

    created = _run(
        runner, db_path, "--json", "run", "create", "--method", METHOD, "--analyst", "hala"
    )
    assert created.exit_code == 0, created.output
    run_id = json.loads(created.stdout)["id"]

    assert (
        _run(
            runner, db_path, "run", "attach", run_id, "--test-id", test_id, "--position", "1"
        ).exit_code
        == 0
    )
    assert _run(runner, db_path, "run", "start", run_id).exit_code == 0

    control = _run(
        runner,
        db_path,
        "--json",
        "run",
        "control",
        run_id,
        "--material",
        QC_MATERIAL,
        "--method-analyte",
        METHOD_ANALYTE,
        "--value",
        "10.1",
    )
    assert control.exit_code == 0, control.output
    assert json.loads(control.stdout)["verdict"] == "pass"
    assert _run(runner, db_path, "run", "complete", run_id).exit_code == 0

    entered = _run(
        runner, db_path, "--actor", "hala", "--json", "result", "enter", test_id, "--value", "7.4"
    )
    assert entered.exit_code == 0, entered.output
    result_id = json.loads(entered.stdout)["id"]
    assert _run(runner, db_path, "--actor", "hala", "result", "verify", result_id).exit_code == 1
    assert _run(runner, db_path, "--actor", "nour", "result", "verify", result_id).exit_code == 0
    released = _run(runner, db_path, "--json", "result", "release", result_id)
    assert released.exit_code == 0, released.output
    assert json.loads(released.stdout)["status"] == "released"

    listed = _run(runner, db_path, "--json", "test", "list", "NW-0001")
    assert listed.exit_code == 0
    assert json.loads(listed.stdout)[0]["status"] == "released"

    history = _run(runner, db_path, "--json", "result", "history", result_id)
    assert history.exit_code == 0, history.output
    actions = [entry["action"] for entry in json.loads(history.stdout)]
    assert actions == ["result.enter", "result.verify", "result.release"]


def test_a_failing_control_stops_the_run_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_catalog(db_path)
    _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline")
    _run(
        runner,
        db_path,
        "sample",
        "register",
        "--client",
        "NW-1",
        "--code",
        "NW-0002",
        "--matrix",
        "soil",
        "--collected-at",
        "2026-03-14T07:00:00Z",
    )
    ordered = _run(
        runner, db_path, "--json", "test", "order", "NW-0002", "--method-analyte", METHOD_ANALYTE
    )
    test_id = json.loads(ordered.stdout)["id"]
    run_id = json.loads(
        _run(
            runner, db_path, "--json", "run", "create", "--method", METHOD, "--analyst", "hala"
        ).stdout
    )["id"]
    _run(runner, db_path, "run", "attach", run_id, "--test-id", test_id, "--position", "1")
    _run(runner, db_path, "run", "start", run_id)
    failed = _run(
        runner,
        db_path,
        "--json",
        "run",
        "control",
        run_id,
        "--material",
        QC_MATERIAL,
        "--method-analyte",
        METHOD_ANALYTE,
        "--value",
        "14.0",
    )
    assert json.loads(failed.stdout)["verdict"] == "fail"
    blocked = _run(runner, db_path, "run", "complete", run_id)
    assert blocked.exit_code == 1
    assert "SP-1100" in blocked.stderr


def test_ordering_on_an_unknown_sample_is_a_clean_failure(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    missing = _run(runner, db_path, "test", "order", "NOPE", "--method-analyte", METHOD_ANALYTE)
    assert missing.exit_code == 2
    assert "SP-1001" in missing.stderr


def test_a_started_run_is_aborted_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    """The case an abort exists for: a run that fails after it started.

    Before the `abandon` move existed this command raised a state error, because
    cancelling a `running` test is refused. The test walks the same path a bench
    lead would: order, create, attach, start, then abort.
    """
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    assert (
        _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline").exit_code
        == 0
    )
    assert (
        _run(
            runner,
            db_path,
            "sample",
            "register",
            "--client",
            "NW-1",
            "--code",
            "NW-0001",
            "--matrix",
            "groundwater",
            "--collected-at",
            "2026-03-14T07:00:00Z",
        ).exit_code
        == 0
    )
    ordered = _run(
        runner, db_path, "--json", "test", "order", "NW-0001", "--method-analyte", METHOD_ANALYTE
    )
    assert ordered.exit_code == 0, ordered.output
    test_id = json.loads(ordered.stdout)["id"]
    created = _run(
        runner, db_path, "--json", "run", "create", "--method", METHOD, "--analyst", "hala"
    )
    run_id = json.loads(created.stdout)["id"]
    assert (
        _run(
            runner, db_path, "run", "attach", run_id, "--test-id", test_id, "--position", "1"
        ).exit_code
        == 0
    )
    assert _run(runner, db_path, "run", "start", run_id).exit_code == 0

    aborted = _run(
        runner, db_path, "--json", "run", "abort", run_id, "--reason", "instrument lost vacuum"
    )
    assert aborted.exit_code == 0, aborted.output
    assert json.loads(aborted.stdout)["status"] == "aborted"

    listed = _run(runner, db_path, "--json", "test", "list", "NW-0001")
    assert listed.exit_code == 0
    assert json.loads(listed.stdout)[0]["status"] == "cancelled"


def test_the_worklist_can_be_narrowed_to_a_day_and_a_state(
    runner: CliRunner, tmp_path: Path
) -> None:
    """`test list` answers the bench's question: what is due by Friday and still open."""
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    assert (
        _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline").exit_code
        == 0
    )
    assert (
        _run(
            runner,
            db_path,
            "sample",
            "register",
            "--client",
            "NW-1",
            "--code",
            "NW-0001",
            "--matrix",
            "groundwater",
            "--collected-at",
            "2026-03-14T07:00:00Z",
        ).exit_code
        == 0
    )
    ordered = _run(
        runner, db_path, "--json", "test", "order", "NW-0001", "--method-analyte", METHOD_ANALYTE
    )
    assert ordered.exit_code == 0, ordered.output
    due = json.loads(ordered.stdout)["due_at"][:10]
    listed = _run(runner, db_path, "--json", "test", "list", "--due-before", due)
    assert listed.exit_code == 0, listed.output
    assert [row["id"] for row in json.loads(listed.stdout)] == [json.loads(ordered.stdout)["id"]]
    empty = _run(runner, db_path, "--json", "test", "list", "--status", "released")
    assert empty.exit_code == 0
    assert json.loads(empty.stdout) == []
