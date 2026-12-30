"""The report commands through the command line."""

from __future__ import annotations

import itertools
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
# an endless counter: the seeds are cheap and a fixed range runs out as tests are added
COUNTER = itertools.count(1)


def _id(prefix: str) -> str:
    value = next(COUNTER)
    return new_id(prefix, clock=CLOCK, random_source=lambda n: bytes([value]) * n)


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


def _seed(db_path: Path) -> None:
    database = Database(db_path, CLOCK).open()
    now = format_instant(START)
    client_id, analyte_id = _id("clt"), _id("ana")
    method_id, method_analyte_id = _id("mth"), _id("mta")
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
    for index, (status, due) in enumerate(
        (("released", "2026-03-15T07:00:00Z"), ("running", "2026-03-12T07:00:00Z"))
    ):
        sample_id, test_id = _id("smp"), _id("tst")
        database.execute(
            """
            INSERT INTO samples (
                id, code, client_id, matrix, collected_at, status, created_at, updated_at
            ) VALUES (?, ?, ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
            """,
            (sample_id, f"NW-000{index + 1}", client_id, now, now),
        )
        database.execute(
            """
            INSERT INTO sample_tests (
                id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
            ) VALUES (?, ?, ?, ?, '2026-03-14T07:00:00Z', ?, 2500, 0)
            """,
            (test_id, sample_id, method_analyte_id, status, due),
        )
        if status == "released":
            database.execute(
                """
                INSERT INTO results (
                    id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                    entered_by, status, verified_at, verified_by
                ) VALUES (?, ?, '7.4', 'none', 1, '2026-03-15T07:00:00Z', 'hala', 'released',
                          '2026-03-15T07:00:00Z', 'nour')
                """,
                (_id("res"), test_id),
            )
    database.close()


def test_turnaround_report_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "tat",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["released"] == 1
    assert payload["releases_by_day"] == [{"day": "2026-03-15", "count": 1}]


def test_workload_and_overdue_reports(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path)
    workload = _run(runner, db_path, "--json", "report", "workload")
    assert workload.exit_code == 0
    assert {"status": "running", "count": 1} in json.loads(workload.stdout)
    overdue = _run(runner, db_path, "--json", "report", "overdue", "--at", "2026-03-20T00:00:00Z")
    assert overdue.exit_code == 0
    assert [row["sample"] for row in json.loads(overdue.stdout)] == ["NW-0002"]


def test_aging_report_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    result = _run(runner, db_path, "--json", "report", "aging", "--at", "2026-04-01")
    assert result.exit_code == 0, result.output
    buckets = {row["bucket"] for row in json.loads(result.stdout)}
    assert buckets == {"current", "1-30", "31-60", "61-90", "90+"}


def test_the_methods_report_names_the_method_that_missed(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    listed = _run(
        runner,
        db_path,
        "--json",
        "report",
        "methods",
        "--from",
        "2026-03-01T00:00:00Z",
        "--to",
        "2026-04-01T00:00:00Z",
        "--target-hours",
        "24",
    )
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert len(rows) == 1
    assert rows[0]["method"] == "IC-NO3"
    assert rows[0]["released"] == 1
    assert rows[0]["met_target_percent"] in (0.0, 100.0)


def test_the_methods_report_says_so_when_nothing_was_released(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    empty = _run(
        runner,
        db_path,
        "report",
        "methods",
        "--from",
        "2026-05-01T00:00:00Z",
        "--to",
        "2026-06-01T00:00:00Z",
    )
    assert empty.exit_code == 0, empty.output
    assert "nothing was released" in empty.output


def test_the_custody_report_names_the_sample_without_a_chain(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    reported = _run(
        runner,
        db_path,
        "--json",
        "report",
        "custody",
        "--from",
        "2026-01-01T00:00:00Z",
        "--to",
        "2027-01-01T00:00:00Z",
    )
    assert reported.exit_code == 0, reported.output
    rows = json.loads(reported.stdout)
    assert {row["problem"] for row in rows} == {"no custody entry"}
    assert len(rows) == 2, "the fixture seeds two samples, neither with a chain"


def test_the_due_report_plans_the_bench_day(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    planned = _run(
        runner,
        db_path,
        "--json",
        "report",
        "due",
        "--at",
        "2026-03-11T00:00:00Z",
        "--within-hours",
        "48",
    )
    assert planned.exit_code == 0, planned.output
    rows = json.loads(planned.stdout)
    assert [row["hours_left"] for row in rows] == [31.0]


def test_the_due_report_writes_the_handover_file(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    target = tmp_path / "handover.csv"
    written = _run(
        runner,
        db_path,
        "report",
        "due",
        "--at",
        "2026-03-11T00:00:00Z",
        "--within-hours",
        "48",
        "--out",
        str(target),
    )
    assert written.exit_code == 0, written.output
    text = target.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "sample,matrix,status,due_at,hours_left,rush"
    assert "31.0" in text


def test_the_days_work_can_be_asked_for_one_client(runner: CliRunner, tmp_path: Path) -> None:
    """`report due --client` narrows the day, and an unknown code is a refusal."""
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path)
    whole = _run(
        runner,
        db_path,
        "--json",
        "report",
        "due",
        "--at",
        "2026-03-11T07:00:00Z",
        "--within-hours",
        "48",
    )
    assert whole.exit_code == 0, whole.output
    assert len(json.loads(whole.stdout)) == 1
    narrowed = _run(
        runner,
        db_path,
        "--json",
        "report",
        "due",
        "--at",
        "2026-03-11T07:00:00Z",
        "--within-hours",
        "48",
        "--client",
        "NW-1",
    )
    assert narrowed.exit_code == 0, narrowed.output
    assert json.loads(narrowed.stdout) == json.loads(whole.stdout)
    unknown = _run(
        runner,
        db_path,
        "--json",
        "report",
        "due",
        "--at",
        "2026-03-14T07:00:00Z",
        "--client",
        "NOPE",
    )
    assert unknown.exit_code == 2
    assert json.loads(unknown.stdout)["error"]["code"] == "HB-1001"


def test_lateness_can_be_asked_for_one_client_through_the_cli(
    runner: CliRunner, tmp_path: Path
) -> None:
    """`report overdue --client` narrows the list, and a bad code is a refusal."""
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed(db_path)
    whole = _run(runner, db_path, "--json", "report", "overdue", "--at", "2026-03-20T00:00:00Z")
    assert whole.exit_code == 0, whole.output
    assert [row["sample"] for row in json.loads(whole.stdout)] == ["NW-0002"]
    narrowed = _run(
        runner,
        db_path,
        "--json",
        "report",
        "overdue",
        "--at",
        "2026-03-20T00:00:00Z",
        "--client",
        "NW-1",
    )
    assert narrowed.exit_code == 0, narrowed.output
    assert json.loads(narrowed.stdout) == json.loads(whole.stdout)
    unknown = _run(
        runner,
        db_path,
        "--json",
        "report",
        "overdue",
        "--at",
        "2026-03-20T00:00:00Z",
        "--client",
        "NOPE",
    )
    assert unknown.exit_code == 2
    assert json.loads(unknown.stdout)["error"]["code"] == "HB-1001"


def test_the_workload_report_can_be_narrowed_to_one_client(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    whole = _run(runner, db_path, "--json", "report", "workload")
    assert whole.exit_code == 0, whole.output
    mine = _run(runner, db_path, "--json", "report", "workload", "--client", "nw-1")
    assert mine.exit_code == 0, mine.output
    # the seeded client owns the whole bench, and the code is read in any case
    assert json.loads(mine.stdout) == json.loads(whole.stdout)
    unknown = _run(runner, db_path, "report", "workload", "--client", "NW-404")
    assert unknown.exit_code == 2
    assert "no such client" in unknown.output


def test_the_bench_reports_take_a_matrix(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    window = ("--at", "2026-03-10T00:00:00Z", "--within-hours", "72")
    whole = _run(runner, db_path, "--json", "report", "due", *window)
    assert whole.exit_code == 0, whole.output
    rows = json.loads(whole.stdout)
    assert rows, "the seeded bench has work inside the horizon"
    named = _run(runner, db_path, "--json", "report", "due", *window, "--matrix", "groundwater")
    assert named.exit_code == 0, named.output
    assert json.loads(named.stdout) == rows
    elsewhere = _run(runner, db_path, "--json", "report", "due", *window, "--matrix", "wastewater")
    assert elsewhere.exit_code == 0, elsewhere.output
    assert json.loads(elsewhere.stdout) == []
    late = _run(
        runner,
        db_path,
        "report",
        "overdue",
        "--at",
        "2026-03-20T00:00:00Z",
        "--matrix",
        "lava",
    )
    assert late.exit_code == 2
    assert "unknown matrix" in late.output


def test_the_turnaround_report_can_be_narrowed_to_one_client(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    window = ("--from", "2026-03-01T00:00:00Z", "--to", "2026-04-01T00:00:00Z")
    whole = _run(runner, db_path, "--json", "report", "tat", *window)
    assert whole.exit_code == 0, whole.output
    mine = _run(runner, db_path, "--json", "report", "tat", *window, "--client", "NW-1")
    assert mine.exit_code == 0, mine.output
    assert json.loads(mine.stdout) == json.loads(whole.stdout)
    unknown = _run(runner, db_path, "report", "tat", *window, "--client", "NW-404")
    assert unknown.exit_code == 2
    assert "no such client" in unknown.output


def test_the_method_table_can_be_narrowed_to_one_client(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    window = ("--from", "2026-03-01T00:00:00Z", "--to", "2026-04-01T00:00:00Z")
    whole = _run(runner, db_path, "--json", "report", "methods", *window)
    assert whole.exit_code == 0, whole.output
    mine = _run(runner, db_path, "--json", "report", "methods", *window, "--client", "NW-1")
    assert mine.exit_code == 0, mine.output
    assert json.loads(mine.stdout) == json.loads(whole.stdout)
    assert _run(runner, db_path, "report", "methods", *window, "--client", "NW-404").exit_code == 2


def test_the_volume_report_counts_by_month(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    window = ("--from", "2026-01-01T00:00:00Z", "--to", "2026-06-01T00:00:00Z")
    listed = _run(runner, db_path, "--json", "report", "volume", *window)
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert rows
    assert {"month", "samples", "tests", "released"} == set(rows[0])
    mine = _run(runner, db_path, "--json", "report", "volume", *window, "--client", "NW-1")
    assert mine.exit_code == 0, mine.output
    assert json.loads(mine.stdout) == rows
    assert _run(runner, db_path, "report", "volume", *window, "--client", "NW-404").exit_code == 2
    reversed_window = _run(
        runner,
        db_path,
        "report",
        "volume",
        "--from",
        "2026-06-01T00:00:00Z",
        "--to",
        "2026-01-01T00:00:00Z",
    )
    assert reversed_window.exit_code == 2


def test_the_tax_report_prints_the_rates_and_the_totals(runner: CliRunner, tmp_path: Path) -> None:
    """The return is read by an accountant: the per-rate rows and one line that adds up."""
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    database = Database(db_path, CLOCK).open()
    try:
        now = format_instant(START)
        database.execute(
            """
            INSERT INTO clients (id, code, name, created_at, updated_at)
            VALUES (?, 'NW-1', 'Northline', ?, ?)
            """,
            ("clt_tax_cli", now, now),
        )
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
            ) VALUES ('inv_tax_cli', 'INV-1', 'clt_tax_cli', '2026-03-01', '2026-03-31', 'issued',
                      '2026-03-31', '2026-04-30', 10000, 1400, 1400, 11400, ?, ?)
            """,
            (now, now),
        )
    finally:
        database.close()
    period = ("--from", "2026-03-01", "--to", "2026-03-31")
    listed = _run(runner, db_path, "--json", "report", "vat", *period)
    assert listed.exit_code == 0, listed.output
    payload = json.loads(listed.stdout)
    assert payload["totals"]["tax_cents"] == 1400
    assert payload["rates"][0]["tax_rate_bp"] == 1400
    text = _run(runner, db_path, "report", "vat", *period)
    assert "tax 1400 cents" in text.output
    assert (
        _run(
            runner, db_path, "report", "vat", "--from", "2026-04-01", "--to", "2026-03-01"
        ).exit_code
        == 2
    )


def test_the_chase_report_lists_what_was_chased_and_what_was_not(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    database = Database(db_path, CLOCK).open()
    try:
        now = format_instant(START)
        database.execute(
            """
            INSERT INTO clients (id, code, name, created_at, updated_at)
            VALUES ('clt_chase', 'NW-1', 'Northline', ?, ?)
            """,
            (now, now),
        )
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
            ) VALUES ('inv_chase', 'INV-9', 'clt_chase', '2026-02-01', '2026-02-28', 'issued',
                      '2026-02-28', '2026-03-05', 5000, 0, 0, 5000, ?, ?)
            """,
            (now, now),
        )
    finally:
        database.close()
    listed = _run(runner, db_path, "--json", "report", "chase", "--at", "2026-03-20")
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert [row["invoice"] for row in rows] == ["INV-9"]
    assert rows[0]["days_overdue"] == 15
    assert rows[0]["reminders"] == 0
    assert (
        _run(runner, db_path, "report", "chase", "--at", "2026-03-20", "--client", "NOPE").exit_code
        == 2
    )
    handover = tmp_path / "chase.csv"
    written = _run(runner, db_path, "report", "chase", "--at", "2026-03-20", "--out", str(handover))
    assert written.exit_code == 0, written.output
    assert (
        handover.read_text(encoding="utf-8").splitlines()[0].startswith("invoice,client,due_date")
    )
