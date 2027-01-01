"""Compliance verdicts through the command line."""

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
COUNTER = iter(range(1, 500))


def _id(prefix: str) -> str:
    value = next(COUNTER)
    return new_id(prefix, clock=CLOCK, random_source=lambda n: bytes([value]) * n)


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


def _seed(db_path: Path, *, value: str) -> tuple[str, str]:
    database = Database(db_path, CLOCK).open()
    now = format_instant(START)
    client_id, site_id = _id("clt"), _id("sit")
    analyte_id, method_id, method_analyte_id = _id("ana"), _id("mth"), _id("mta")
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
        INSERT INTO sites (id, client_id, code, name, matrix, created_at)
        VALUES (?, ?, 'S-1', 'Borehole 1', 'groundwater', ?)
        """,
        (site_id, client_id, now),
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
        INSERT INTO permit_limits (
            id, site_id, analyte_id, comparison, lower_value, upper_value, unit,
            effective_from, effective_to, created_at
        ) VALUES (?, ?, ?, 'max', NULL, '10.0', 'mg/L', '2026-01-01', NULL, ?)
        """,
        (_id("prm"), site_id, analyte_id, now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, site_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (sample_id, client_id, site_id, now, now),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (test_id, sample_id, method_analyte_id),
    )
    database.execute(
        """
        INSERT INTO results (
            id, sample_test_id, value, qualifier, dilution_factor, entered_at,
            entered_by, status, verified_at, verified_by
        ) VALUES (?, ?, ?, 'none', 1, ?, 'hala', 'released', ?, 'nour')
        """,
        (_id("res"), test_id, value, now, now),
    )
    database.close()
    return site_id, sample_id


def test_a_result_within_the_limit_passes(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path, value="7.4")
    result = _run(runner, db_path, "--json", "site", "compliance", "NW-0001")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload[0]["verdict"] == "pass"
    assert payload[0]["limit"] == "<= 10.0 mg/L"


def test_an_exceedance_exits_with_one(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="12.5")
    result = _run(runner, db_path, "site", "compliance", "NW-0001")
    assert result.exit_code == 1
    assert "exceed" in result.output


def test_a_site_and_its_limit_can_be_added_from_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    assert (
        _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline").exit_code
        == 0
    )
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
    site = _run(
        runner,
        db_path,
        "--json",
        "site",
        "add",
        "--client",
        "NW-1",
        "--code",
        "S-1",
        "--name",
        "Borehole 1",
        "--matrix",
        "groundwater",
    )
    assert site.exit_code == 0, site.output
    site_id = json.loads(site.stdout)["id"]
    limit = _run(
        runner,
        db_path,
        "--json",
        "site",
        "limit",
        "--site",
        site_id,
        "--analyte",
        "NO3",
        "--comparison",
        "max",
        "--unit",
        "mg/L",
        "--from",
        "2026-01-01",
        "--upper",
        "10.0",
    )
    assert limit.exit_code == 0, limit.output
    assert json.loads(limit.stdout)["id"].startswith("prm_")


def test_a_limit_without_its_bound_is_refused(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline")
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
    )
    site = _run(
        runner,
        db_path,
        "--json",
        "site",
        "add",
        "--client",
        "NW-1",
        "--code",
        "S-1",
        "--name",
        "Borehole 1",
        "--matrix",
        "soil",
    )
    site_id = json.loads(site.stdout)["id"]
    bad = _run(
        runner,
        db_path,
        "site",
        "limit",
        "--site",
        site_id,
        "--analyte",
        "NO3",
        "--comparison",
        "max",
        "--unit",
        "mg/L",
        "--from",
        "2026-01-01",
    )
    assert bad.exit_code == 2
    assert "SP-1000" in bad.stderr


def test_compliance_on_an_unknown_sample_is_a_clean_failure(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    missing = _run(runner, db_path, "site", "compliance", "NOPE")
    assert missing.exit_code == 2
    assert "SP-1001" in missing.stderr


def test_the_client_report_counts_what_was_assessed(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path, value="7.4")
    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "compliance",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["client"] == "NW-1"
    assert payload["samples"] == 1
    assert payload["assessed"] == 1
    assert payload["passed"] == 1
    assert payload["failed"] == 0
    assert payload["exceedances"] == []


def test_the_client_report_lists_the_limit_that_was_broken(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="12.5")
    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "compliance",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
    )
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["failed"] == 1
    assert payload["exceedances"][0]["sample"] == "NW-0001"
    assert payload["exceedances"][0]["limit"] == "<= 10.0 mg/L"
    assert payload["exceedances"][0]["verdict"] == "exceed"


def test_the_client_report_only_covers_the_window(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="12.5")
    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "compliance",
        "--client",
        "NW-1",
        "--from",
        "2026-05-01T00:00:00Z",
        "--to",
        "2026-06-01T00:00:00Z",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["samples"] == 0
    assert payload["assessed"] == 0


def test_the_client_report_needs_a_known_client(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="7.4")
    result = _run(
        runner,
        db_path,
        "report",
        "compliance",
        "--client",
        "NW-9",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
    )
    assert result.exit_code == 2
    assert "no such client" in result.output


def test_the_client_report_rejects_an_empty_window(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="7.4")
    result = _run(
        runner,
        db_path,
        "report",
        "compliance",
        "--client",
        "NW-1",
        "--from",
        "2026-04-01T00:00:00Z",
        "--to",
        "2026-03-01T00:00:00Z",
    )
    assert result.exit_code == 2
    assert "must end after it starts" in result.output


def test_the_client_report_can_be_narrowed_to_one_site(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="12.5")
    narrowed = _run(
        runner,
        db_path,
        "--json",
        "report",
        "compliance",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
        "--site",
        "S-1",
    )
    assert narrowed.exit_code == 1, narrowed.output
    payload = json.loads(narrowed.stdout)
    assert payload["site"] == "S-1"
    assert payload["samples"] == 1

    elsewhere = _run(
        runner,
        db_path,
        "report",
        "compliance",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
        "--site",
        "S-9",
    )
    assert elsewhere.exit_code == 2
    assert "no such site" in elsewhere.output


def test_the_site_report_puts_each_site_on_its_own_line(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="12.5")
    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "sites",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert len(payload) == 1
    assert payload[0]["site"] == "S-1"
    assert payload[0]["assessed"] == 1
    assert payload[0]["failed"] == 1


def test_the_trend_reports_one_line_per_site_and_month(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="12.5")
    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "trend",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-05-01T00:00:00Z",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert len(payload) == 1
    assert payload[0]["site"] == "S-1"
    assert payload[0]["month"] == "2026-03"
    assert payload[0]["failed"] == 1
    assert payload[0]["assessed"] == 1


def test_a_month_without_monitoring_is_not_reported_as_a_pass(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="7.4")
    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "trend",
        "--client",
        "NW-1",
        "--from",
        "2026-01-01T00:00:00Z",
        "--to",
        "2026-06-01T00:00:00Z",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert [row["month"] for row in payload] == ["2026-03"]


def test_the_site_report_can_be_written_to_a_file(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path, value="12.5")
    target = tmp_path / "sites.csv"
    result = _run(
        runner,
        db_path,
        "report",
        "sites",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
        "--out",
        str(target),
    )
    assert result.exit_code == 0, result.output
    assert "wrote 1 rows" in result.output
    body = target.read_text(encoding="utf-8")
    assert body.startswith("site,name,samples,assessed,passed,failed,indeterminate")
    assert "S-1" in body


def test_the_site_list_and_one_site_are_readable(runner: CliRunner, tmp_path: Path) -> None:
    """A site can be registered and given a limit; it can now be found again."""
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    assert (
        _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline").exit_code
        == 0
    )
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
    created = _run(
        runner,
        db_path,
        "--json",
        "site",
        "add",
        "--client",
        "NW-1",
        "--code",
        "S-1",
        "--name",
        "Well 1",
        "--matrix",
        "groundwater",
    )
    assert created.exit_code == 0, created.output
    site_id = json.loads(created.stdout)["id"]
    listed = _run(runner, db_path, "--json", "site", "list")
    assert listed.exit_code == 0, listed.output
    assert json.loads(listed.stdout)[0]["code"] == "S-1"
    assert (
        _run(
            runner,
            db_path,
            "site",
            "limit",
            "--site",
            site_id,
            "--analyte",
            "NO3",
            "--comparison",
            "max",
            "--unit",
            "mg/L",
            "--from",
            "2026-01-01",
            "--upper",
            "50",
        ).exit_code
        == 0
    )
    shown = _run(runner, db_path, "--json", "site", "show", "--site", site_id)
    assert shown.exit_code == 0, shown.output
    payload = json.loads(shown.stdout)
    assert payload["site"]["code"] == "S-1"
    assert payload["limits"][0]["analyte"] == "NO3"
    assert payload["limits"][0]["upper_value"] == "50"
    assert _run(runner, db_path, "site", "show", "--site", "sit_NOPE").exit_code == 2
    assert _run(runner, db_path, "site", "list", "--client", "NOPE").exit_code == 2
