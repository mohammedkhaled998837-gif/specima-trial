"""Bulk result entry: one savepoint per row, refusals reported by line."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.importer import run_rows

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
COUNTER = iter(range(1, 100))


def _id(prefix: str) -> str:
    value = next(COUNTER)
    return new_id(prefix, clock=CLOCK, random_source=lambda n: bytes([value]) * n)


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _seed(db_path: Path) -> None:
    """One running sample with a nitrate test ordered on it."""
    database = Database(db_path, CLOCK).open()
    now = format_instant(START)
    client_id, analyte_id, method_id, method_analyte_id = (
        _id("clt"),
        _id("ana"),
        _id("mth"),
        _id("mta"),
    )
    sample_id, test_id = _id("smp"), _id("tst")
    database.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (client_id, now, now),
    )
    database.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (analyte_id, now),
    )
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (method_id, now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (method_analyte_id, method_id, analyte_id, now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'received', ?, ?)
        """,
        (sample_id, client_id, now, now),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'running', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (test_id, sample_id, method_analyte_id),
    )
    database.close()


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "results.csv"
    path.write_text(body, encoding="utf-8")
    return path


def test_a_good_row_lands(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run = runner.invoke(main, ["--db", str(db_path), "db", "init"])
    assert _run.exit_code == 0, _run.output
    _seed(db_path)
    source = _write(tmp_path, "sample,analyte,value\nNW-0001,NO3,7.4\n")
    result = runner.invoke(main, ["--db", str(db_path), "--json", "result", "import", str(source)])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["imported"] == 1
    assert payload["failed"] == 0
    assert payload["complete"] is True


def test_a_bad_row_is_reported_and_the_rest_land(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner.invoke(main, ["--db", str(db_path), "db", "init"])
    _seed(db_path)
    source = _write(tmp_path, "sample,analyte,value\nNW-9999,NO3,7.4\nNW-0001,NO3,8.1\n")
    result = runner.invoke(main, ["--db", str(db_path), "--json", "result", "import", str(source)])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["imported"] == 1
    assert payload["failed"] == 1
    assert payload["failures"][0]["line"] == 2
    assert "unknown sample" in payload["failures"][0]["reason"]


def test_an_analyte_that_was_not_ordered_is_refused(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner.invoke(main, ["--db", str(db_path), "db", "init"])
    _seed(db_path)
    source = _write(tmp_path, "sample,analyte,value\nNW-0001,PO4,1.2\n")
    result = runner.invoke(main, ["--db", str(db_path), "--json", "result", "import", str(source)])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert "no ordered test" in payload["failures"][0]["reason"]


def test_a_file_without_the_required_columns_is_unusable(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner.invoke(main, ["--db", str(db_path), "db", "init"])
    _seed(db_path)
    source = _write(tmp_path, "sample,value\nNW-0001,7.4\n")
    result = runner.invoke(main, ["--db", str(db_path), "result", "import", str(source)])
    assert result.exit_code == 2
    assert "missing required columns" in result.output


def test_a_qualifier_travels_with_the_value(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner.invoke(main, ["--db", str(db_path), "db", "init"])
    _seed(db_path)
    source = _write(tmp_path, "sample,analyte,value,qualifier\nNW-0001,NO3,<0.5,non_detect\n")
    result = runner.invoke(main, ["--db", str(db_path), "--json", "result", "import", str(source)])
    assert result.exit_code == 0, result.output
    database = Database(db_path, CLOCK).open()
    row = database.query_one("SELECT value, qualifier FROM results")
    database.close()
    assert row is not None
    assert row["value"] == "0.5"
    assert row["qualifier"] == "non_detect"


def test_the_export_round_trips_through_the_import(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner.invoke(main, ["--db", str(db_path), "db", "init"])
    _seed(db_path)
    entered = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "result",
            "import",
            str(_write(tmp_path, "sample,analyte,value\nNW-0001,NO3,7.4\n")),
        ],
    )
    assert entered.exit_code == 0, entered.output
    exported = runner.invoke(
        main, ["--db", str(db_path), "result", "export", "--sample", "NW-0001"]
    )
    assert exported.exit_code == 0, exported.output
    lines = exported.stdout.strip().splitlines()
    assert lines[0].startswith("sample,analyte,value,qualifier")
    assert lines[1].startswith("NW-0001,NO3,7.4,none,mg/L,draft")


def test_the_export_can_be_written_to_a_file(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner.invoke(main, ["--db", str(db_path), "db", "init"])
    _seed(db_path)
    runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "result",
            "import",
            str(_write(tmp_path, "sample,analyte,value\nNW-0001,NO3,7.4\n")),
        ],
    )
    target = tmp_path / "out.csv"
    result = runner.invoke(
        main,
        ["--db", str(db_path), "result", "export", "--sample", "NW-0001", "--to", str(target)],
    )
    assert result.exit_code == 0, result.output
    assert "wrote 1 rows" in result.output
    assert "NW-0001,NO3,7.4" in target.read_text(encoding="utf-8")


def test_exporting_an_unknown_sample_is_unusable(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner.invoke(main, ["--db", str(db_path), "db", "init"])
    _seed(db_path)
    result = runner.invoke(main, ["--db", str(db_path), "result", "export", "--sample", "NW-9"])
    assert result.exit_code == 2
    assert "unknown sample" in result.output


def test_a_programming_error_is_not_reported_as_a_bad_row(tmp_path: Path) -> None:
    """A defect in the importer must not look like bad client data.

    The row runner used to catch every exception and file it under "line 4: bad
    row", which turns a NameError or a TypeError into a report nobody reads twice.
    Only the package's own errors are a bad row; anything else is a crash.
    """
    text = "code,client,matrix,collected_at\nA1,NW-1,water,2026-03-14\n"
    reader = csv.DictReader(io.StringIO(text))
    database = Database(tmp_path / "lab.db", FixedClock(START)).open()
    try:

        def explode(_row: dict[str, str]) -> str:
            raise TypeError("a defect, not a bad row")

        with pytest.raises(TypeError):
            run_rows(database, reader, label=lambda row: row.get("code", ""), handle=explode)
    finally:
        database.close()
