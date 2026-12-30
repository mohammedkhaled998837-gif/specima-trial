"""Building the catalog from the command line, then using it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima.cli.main import main


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


def _catalog(runner: CliRunner, db_path: Path) -> str:
    assert _run(runner, db_path, "db", "init").exit_code == 0
    assert (
        _run(
            runner,
            db_path,
            "catalog",
            "analyte-add",
            "--code",
            "NO3",
            "--name",
            "Nitrate",
            "--unit",
            "mg/L",
        ).exit_code
        == 0
    )
    assert (
        _run(
            runner,
            db_path,
            "catalog",
            "method-add",
            "--code",
            "IC-NO3",
            "--name",
            "Nitrate by ion chromatography",
            "--technique",
            "IC",
        ).exit_code
        == 0
    )
    entry = _run(
        runner,
        db_path,
        "--json",
        "catalog",
        "method-analyte-add",
        "--method",
        "IC-NO3",
        "--analyte",
        "NO3",
        "--unit",
        "mg/L",
        "--detection-limit",
        "0.5",
        "--reporting-limit",
        "0.5",
        "--hold-hours",
        "48",
        "--price-cents",
        "2500",
    )
    assert entry.exit_code == 0, entry.output
    return str(json.loads(entry.stdout)["id"])


def test_the_catalog_can_be_built_and_used_without_sql(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    method_analyte_id = _catalog(runner, db_path)
    assert (
        _run(
            runner,
            db_path,
            "catalog",
            "material-add",
            "--code",
            "QC-NORM",
            "--lot",
            "L-77",
            "--level",
            "normal",
            "--method",
            "IC-NO3",
            "--expiry",
            "2026-12-31",
        ).exit_code
        == 0
    )
    assert (
        _run(
            runner,
            db_path,
            "catalog",
            "limits-set",
            "--material",
            "QC-NORM",
            "--method-analyte",
            method_analyte_id,
            "--mean",
            "10.0",
            "--sd",
            "1.0",
            "--from",
            "2026-01-01",
        ).exit_code
        == 0
    )
    counts = _run(runner, db_path, "--json", "catalog", "show")
    assert counts.exit_code == 0
    assert json.loads(counts.stdout)["method_analytes"] == 1

    _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline")
    _run(
        runner,
        db_path,
        "sample",
        "register",
        "--client",
        "NW-1",
        "--code",
        "NW-1-1",
        "--matrix",
        "groundwater",
        "--collected-at",
        "2026-03-14T07:00:00Z",
    )
    ordered = _run(
        runner, db_path, "--json", "test", "order", "NW-1-1", "--method-analyte", method_analyte_id
    )
    assert ordered.exit_code == 0, ordered.output
    assert json.loads(ordered.stdout)["price_cents"] == 2500


def test_a_duplicate_analyte_code_is_refused(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _catalog(runner, db_path)
    again = _run(
        runner,
        db_path,
        "catalog",
        "analyte-add",
        "--code",
        "NO3",
        "--name",
        "Nitrate again",
        "--unit",
        "mg/L",
    )
    assert again.exit_code == 2
    assert "HB-1002" in again.stderr


def test_a_reporting_limit_below_the_detection_limit_is_refused(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    _catalog(runner, db_path)
    bad = _run(
        runner,
        db_path,
        "catalog",
        "method-analyte-add",
        "--method",
        "IC-NO3",
        "--analyte",
        "NO3",
        "--unit",
        "mg/L",
        "--detection-limit",
        "0.5",
        "--reporting-limit",
        "0.2",
        "--hold-hours",
        "48",
        "--price-cents",
        "2500",
    )
    assert bad.exit_code == 2
    assert "HB-1000" in bad.stderr


def test_the_catalog_lists_its_analytes_and_methods(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    assert (
        _run(
            runner,
            db_path,
            "catalog",
            "analyte-add",
            "--code",
            "NO3",
            "--name",
            "Nitrate",
            "--unit",
            "mg/L",
        ).exit_code
        == 0
    )
    assert (
        _run(
            runner,
            db_path,
            "catalog",
            "method-add",
            "--code",
            "IC-NO3",
            "--name",
            "IC nitrate",
            "--technique",
            "IC",
        ).exit_code
        == 0
    )
    analytes = _run(runner, db_path, "--json", "catalog", "analytes")
    assert analytes.exit_code == 0, analytes.output
    assert json.loads(analytes.stdout)[0]["code"] == "NO3"
    methods = _run(runner, db_path, "--json", "catalog", "methods")
    assert methods.exit_code == 0, methods.output
    assert json.loads(methods.stdout)[0]["code"] == "IC-NO3"
