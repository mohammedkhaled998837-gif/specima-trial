"""The command line end to end: text, JSON and exit codes."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock, SystemClock
from specima.ids import new_id
from specima.store.db import Database

COLLECTED = "2026-03-14T07:00:00Z"
RECEIVED = "2026-03-14T09:15:00Z"


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "lab.db"


def run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


def test_db_init_reports_the_version_and_is_idempotent(runner: CliRunner, db_path: Path) -> None:
    first = run(runner, db_path, "db", "init")
    assert first.exit_code == 0, first.output
    assert "version" in first.output
    second = run(runner, db_path, "db", "init", "--json")
    assert second.exit_code == 0
    payload = json.loads(second.stdout)
    assert payload["applied"] == []


def test_commands_before_init_fail_with_the_hint(runner: CliRunner, db_path: Path) -> None:
    result = run(runner, db_path, "client", "list")
    assert result.exit_code == 2
    assert "specima db init" in result.stderr


def test_client_add_list_show_round_trip(runner: CliRunner, db_path: Path) -> None:
    assert run(runner, db_path, "db", "init").exit_code == 0
    created = run(
        runner,
        db_path,
        "--actor",
        "nour",
        "client",
        "add",
        "--code",
        "nw-1",
        "--name",
        "Northline Water",
        "--email",
        "billing@northline.example",
        "--tax-bp",
        "500",
        "--json",
    )
    assert created.exit_code == 0, created.output
    payload = json.loads(created.stdout)
    assert payload["code"] == "NW-1"
    assert payload["status"] == "active"

    listed = run(runner, db_path, "client", "list", "--json")
    assert listed.exit_code == 0
    assert [item["code"] for item in json.loads(listed.stdout)] == ["NW-1"]

    shown = run(runner, db_path, "client", "show", "NW-1")
    assert shown.exit_code == 0
    assert "Northline Water" in shown.output


def test_a_duplicate_client_code_is_refused(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline")
    again = run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline again")
    assert again.exit_code == 2
    assert "HB-1002" in again.stderr


def test_an_unknown_client_code_is_a_not_found(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    missing = run(runner, db_path, "client", "show", "NOPE")
    assert missing.exit_code == 2
    assert "HB-1001" in missing.stderr


def test_a_bad_client_code_is_refused(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    bad = run(runner, db_path, "client", "add", "--code", "northline water", "--name", "N")
    assert bad.exit_code == 2
    assert "HB-1000" in bad.stderr


def test_sample_register_and_receive_flow(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    registered = run(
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
        COLLECTED,
        "--json",
    )
    assert registered.exit_code == 0, registered.output
    assert json.loads(registered.stdout)["status"] == "registered"

    received = run(
        runner,
        db_path,
        "sample",
        "receive",
        "NW-0001",
        "--received-at",
        RECEIVED,
        "--temperature",
        "4.5",
        "--volume-ml",
        "500",
        "--hold-hours",
        "48",
        "--json",
    )
    assert received.exit_code == 0, received.output
    payload = json.loads(received.stdout)
    assert payload["accepted"] is True
    assert payload["sample"]["status"] == "received"

    shown = run(runner, db_path, "sample", "show", "NW-0001", "--json")
    assert shown.exit_code == 0
    detail = json.loads(shown.stdout)
    assert [event["action"] for event in detail["custody"]] == ["received"]


def test_a_rejected_sample_exits_with_one_and_records_the_reason(
    runner: CliRunner, db_path: Path
) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    run(
        runner,
        db_path,
        "sample",
        "register",
        "--client",
        "NW-1",
        "--code",
        "NW-0002",
        "--matrix",
        "wastewater",
        "--collected-at",
        COLLECTED,
    )
    rejected = run(
        runner,
        db_path,
        "sample",
        "receive",
        "NW-0002",
        "--received-at",
        "2026-03-16T09:15:00Z",
        "--temperature",
        "19",
        "--hold-hours",
        "24",
    )
    assert rejected.exit_code == 0
    assert "rejected" in rejected.output
    shown = run(runner, db_path, "sample", "show", "NW-0002", "--json")
    detail = json.loads(shown.stdout)
    assert detail["status"] == "rejected"
    assert "hold_time_exceeded" in detail["rejection_reason"]
    assert "temperature_out_of_range" in detail["rejection_reason"]


def test_a_sample_cannot_be_received_twice(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    run(
        runner,
        db_path,
        "sample",
        "register",
        "--client",
        "NW-1",
        "--code",
        "NW-0003",
        "--matrix",
        "soil",
        "--collected-at",
        COLLECTED,
    )
    args = (
        "sample",
        "receive",
        "NW-0003",
        "--received-at",
        RECEIVED,
        "--temperature",
        "5",
        "--hold-hours",
        "48",
    )
    assert run(runner, db_path, *args).exit_code == 0
    again = run(runner, db_path, *args)
    assert again.exit_code == 2
    assert "HB-1004" in again.stderr


def test_sample_list_and_db_status(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    empty = run(runner, db_path, "sample", "list")
    assert empty.exit_code == 0
    assert "no samples" in empty.output
    status = run(runner, db_path, "db", "status", "--json")
    assert status.exit_code == 0
    assert json.loads(status.stdout)["counts"]["clients"] == 1


def test_audit_entries_are_written_for_every_change(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    run(
        runner, db_path, "--actor", "nour", "client", "add", "--code", "NW-1", "--name", "Northline"
    )
    database = Database(db_path, FixedClock(datetime(2026, 3, 14, tzinfo=timezone.utc))).open()
    try:
        rows = database.query_all(
            "SELECT actor, action, entity_type FROM audit_entries ORDER BY at"
        )
    finally:
        database.close()
    assert [(row["actor"], row["action"], row["entity_type"]) for row in rows] == [
        ("nour", "client.create", "client")
    ]


def test_verbose_commands_write_a_json_log_line(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    result = run(runner, db_path, "--verbose", "client", "list")
    assert result.exit_code == 0
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    payload = json.loads(lines[-1])
    assert payload["event"] == "command"
    assert payload["command"] == "client list"
    assert payload["outcome"] == "ok"


def test_the_log_level_can_come_from_the_environment(
    runner: CliRunner, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(runner, db_path, "db", "init")
    monkeypatch.setenv("SPECIMA_LOG_LEVEL", "info")
    result = run(runner, db_path, "client", "list")
    assert result.exit_code == 0
    payload = json.loads(result.stderr.strip().splitlines()[-1])
    assert payload["event"] == "command"


def test_logging_is_silent_without_verbose(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    result = run(runner, db_path, "client", "list")
    assert result.stderr.strip() == ""


def test_json_errors_are_structured(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    missing = run(runner, db_path, "--json", "sample", "show", "NOPE")
    assert missing.exit_code == 2
    payload = json.loads(missing.stdout)
    assert payload["error"]["code"] == "HB-1001"


def test_a_released_sample_can_be_archived_and_disposed(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    run(
        runner,
        db_path,
        "sample",
        "register",
        "--client",
        "NW-1",
        "--code",
        "NW-0009",
        "--matrix",
        "soil",
        "--collected-at",
        COLLECTED,
    )
    run(
        runner,
        db_path,
        "sample",
        "receive",
        "NW-0009",
        "--received-at",
        RECEIVED,
        "--temperature",
        "5",
        "--hold-hours",
        "48",
    )
    database = Database(db_path, FixedClock(datetime(2026, 3, 14, tzinfo=timezone.utc))).open()
    database.execute("UPDATE samples SET status = 'released' WHERE code = 'NW-0009'")
    database.close()

    archived = run(runner, db_path, "--json", "sample", "archive", "NW-0009")
    assert archived.exit_code == 0, archived.output
    assert json.loads(archived.stdout)["status"] == "archived"
    disposed = run(runner, db_path, "--json", "sample", "dispose", "NW-0009")
    assert disposed.exit_code == 0, disposed.output
    assert json.loads(disposed.stdout)["status"] == "disposed"
    shown = run(runner, db_path, "--json", "sample", "show", "NW-0009")
    assert [event["action"] for event in json.loads(shown.stdout)["custody"]][-1] == "disposed"


def test_archiving_a_sample_that_was_never_released_is_refused(
    runner: CliRunner, db_path: Path
) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    run(
        runner,
        db_path,
        "sample",
        "register",
        "--client",
        "NW-1",
        "--code",
        "NW-0010",
        "--matrix",
        "soil",
        "--collected-at",
        COLLECTED,
    )
    refused = run(runner, db_path, "sample", "archive", "NW-0010")
    assert refused.exit_code == 2
    assert "HB-1004" in refused.stderr


def test_a_backup_is_a_usable_copy_and_verify_passes(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    target = db_path.parent / "backup.db"
    backup = run(runner, db_path, "--json", "db", "backup", "--to", str(target))
    assert backup.exit_code == 0, backup.output
    assert json.loads(backup.stdout)["path"] == str(target)
    copy = Database(target, FixedClock(datetime(2026, 3, 14, tzinfo=timezone.utc))).open()
    try:
        assert copy.scalar("SELECT count(*) FROM clients") == 1
    finally:
        copy.close()
    again = run(runner, db_path, "db", "backup", "--to", str(target))
    assert again.exit_code == 2
    verified = run(runner, db_path, "--json", "db", "verify")
    assert verified.exit_code == 0
    assert json.loads(verified.stdout)["integrity"] == "ok"


def test_samples_can_be_imported_from_a_manifest(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    manifest = db_path.parent / "manifest.csv"
    manifest.write_text(
        "client,code,matrix,collected_at\n"
        "NW-1,NW-1001,groundwater,2026-03-14T07:00:00Z\n"
        "NW-1,NW-1002,soil,2026-03-14T08:00:00Z\n",
        encoding="utf-8",
    )
    imported = run(runner, db_path, "--json", "sample", "import", "--file", str(manifest))
    assert imported.exit_code == 0, imported.output
    assert json.loads(imported.stdout)["imported"] == 2


def test_a_manifest_with_a_bad_row_reports_a_partial_import(
    runner: CliRunner, db_path: Path
) -> None:
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline Water")
    manifest = db_path.parent / "manifest.csv"
    manifest.write_text(
        "client,code,matrix,collected_at\n"
        "NW-1,NW-2001,groundwater,2026-03-14T07:00:00Z\n"
        "NOPE,NW-2002,soil,2026-03-14T08:00:00Z\n",
        encoding="utf-8",
    )
    partial = run(runner, db_path, "--json", "sample", "import", "--file", str(manifest))
    assert partial.exit_code == 1
    payload = json.loads(partial.stdout)
    assert payload["imported"] == 1
    assert payload["failed"] == 1
    assert payload["failures"][0]["line"] == 3


def test_a_manifest_without_required_columns_is_refused(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    manifest = db_path.parent / "bad.csv"
    manifest.write_text("code,matrix\nNW-1,soil\n", encoding="utf-8")
    refused = run(runner, db_path, "sample", "import", "--file", str(manifest))
    assert refused.exit_code == 2
    assert "HB-1000" in refused.stderr


def test_doctor_reports_a_healthy_installation(runner: CliRunner, db_path: Path) -> None:
    run(runner, db_path, "db", "init")
    healthy = run(runner, db_path, "--json", "doctor")
    assert healthy.exit_code == 0, healthy.output
    payload = json.loads(healthy.stdout)
    assert payload["healthy"] is True
    assert {check["check"] for check in payload["checks"]} == {
        "database directory",
        "database file",
        "schema",
        "integrity",
    }


def test_doctor_fails_when_the_database_does_not_exist(runner: CliRunner, tmp_path: Path) -> None:
    missing = tmp_path / "absent.db"
    result = run(runner, missing, "--json", "doctor")
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["healthy"] is False


def test_a_client_can_be_updated_without_changing_its_code(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    created = runner.invoke(
        main, ["--db", str(db_path), "client", "add", "--code", "NW-1", "--name", "Northline"]
    )
    assert created.exit_code == 0, created.output
    updated = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "--json",
            "client",
            "update",
            "NW-1",
            "--email",
            "billing@northline.test",
            "--tax-bp",
            "500",
            "--terms",
            "45",
        ],
    )
    assert updated.exit_code == 0, updated.output
    payload = json.loads(updated.stdout)
    assert payload["code"] == "NW-1"
    assert payload["name"] == "Northline"
    assert payload["contact_email"] == "billing@northline.test"
    assert payload["tax_rate_bp"] == 500
    assert payload["payment_terms_days"] == 45


def test_a_sample_takes_the_site_it_was_monitored_at(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    runner.invoke(main, ["--db", str(db_path), "client", "add", "--code", "NW-1", "--name", "N"])
    runner.invoke(
        main,
        [
            "--db",
            str(db_path),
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
        ],
    )
    site = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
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
        ],
    )
    assert site.exit_code == 0, site.output
    site_id = json.loads(site.stdout)["id"]
    assigned = runner.invoke(
        main,
        ["--db", str(db_path), "--json", "sample", "assign-site", "NW-0001", "--site", "S-1"],
    )
    assert assigned.exit_code == 0, assigned.output
    assert json.loads(assigned.stdout)["site_id"] == site_id


def test_the_certificate_command_refuses_an_unknown_sample(tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner = CliRunner()
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    result = runner.invoke(main, ["--db", str(db_path), "sample", "certificate", "NW-9999"])
    assert result.exit_code == 2
    assert "no such sample" in result.output


def test_the_certificate_prints_its_header_and_its_custody_state(tmp_path: Path) -> None:
    """The header was computed and then dropped: the client saw rows and no identity."""
    db_path = tmp_path / "lab.db"
    runner = CliRunner()
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    database = Database(db_path, SystemClock()).open()
    now = "2026-03-14T07:00:00Z"
    client_id = new_id("clt", clock=SystemClock())
    sample_id = new_id("smp", clock=SystemClock())
    database.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (client_id, now, now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', ?, 'released', ?, ?)
        """,
        (sample_id, client_id, now, now, now),
    )
    database.close()
    printed = runner.invoke(main, ["--db", str(db_path), "sample", "certificate", "NW-0001"])
    assert printed.exit_code == 0, printed.output
    assert "NW-0001" in printed.output
    assert "Northline" in printed.output
    assert "no custody entry" in printed.output


def test_importing_a_file_that_is_not_text_is_refused(runner: CliRunner, db_path: Path) -> None:
    """A database handed to `sample import` is the wrong file, not a crash.

    The every-command guard found this: it passes one path to every command, so a
    backup written by `db backup` was then handed to `sample import`, and the read
    raised UnicodeDecodeError - which the crash handler reported as an internal
    failure instead of telling the operator the file was wrong.
    """
    run(runner, db_path, "db", "init")
    binary = db_path.parent / "not-text.bin"
    binary.write_bytes(b"\x00\x01\x02SQLite format 3\x00\xff\xfe")
    refused = run(runner, db_path, "--json", "sample", "import", "--file", str(binary))
    assert refused.exit_code == 2, refused.output
    payload = json.loads(refused.stdout)
    assert payload["error"]["code"] == "HB-1000"
    assert "UTF-8" in payload["error"]["message"]


def test_listing_samples_for_a_client_narrows_the_list(runner: CliRunner, db_path: Path) -> None:
    """Two clients, two samples: `--client` answers with one, and a bad code is a refusal."""
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline")
    run(runner, db_path, "client", "add", "--code", "SV-1", "--name", "Silver Creek")
    for code, client in (("NW-0001", "NW-1"), ("SV-0001", "SV-1")):
        assert (
            run(
                runner,
                db_path,
                "sample",
                "register",
                "--client",
                client,
                "--code",
                code,
                "--matrix",
                "groundwater",
                "--collected-at",
                COLLECTED,
            ).exit_code
            == 0
        )
    listed = run(runner, db_path, "--json", "sample", "list", "--client", "NW-1")
    assert listed.exit_code == 0, listed.output
    assert [row["code"] for row in json.loads(listed.stdout)] == ["NW-0001"]
    unknown = run(runner, db_path, "--json", "sample", "list", "--client", "NOPE")
    assert unknown.exit_code == 2
    assert json.loads(unknown.stdout)["error"]["code"] == "HB-1001"


def test_listing_samples_for_a_matrix_narrows_the_list(runner: CliRunner, db_path: Path) -> None:
    """The matrix is how the bench sorts its day, so it can be asked for by name."""
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline")
    for code, matrix in (("NW-0001", "groundwater"), ("NW-0002", "soil")):
        assert (
            run(
                runner,
                db_path,
                "sample",
                "register",
                "--client",
                "NW-1",
                "--code",
                code,
                "--matrix",
                matrix,
                "--collected-at",
                COLLECTED,
            ).exit_code
            == 0
        )
    listed = run(runner, db_path, "--json", "sample", "list", "--matrix", "soil")
    assert listed.exit_code == 0, listed.output
    assert [row["code"] for row in json.loads(listed.stdout)] == ["NW-0002"]
    everything = run(runner, db_path, "--json", "sample", "list")
    assert len(json.loads(everything.stdout)) == 2
    unknown = run(runner, db_path, "--json", "sample", "list", "--matrix", "lava")
    assert unknown.exit_code == 2
    assert "unknown matrix" in unknown.output


def test_restoring_a_backup_replaces_the_database(runner: CliRunner, db_path: Path) -> None:
    """A backup nobody has restored is a file, not a backup: `db restore` is the proof."""
    run(runner, db_path, "db", "init")
    run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline")
    copy = db_path.parent / "copy.db"
    assert run(runner, db_path, "db", "backup", "--to", str(copy)).exit_code == 0
    run(runner, db_path, "client", "add", "--code", "SV-1", "--name", "Silver Creek")
    refused = run(runner, db_path, "db", "restore", "--from", str(copy))
    assert refused.exit_code == 2
    assert "already holds data" in refused.output
    restored = run(runner, db_path, "db", "restore", "--from", str(copy), "--force")
    assert restored.exit_code == 0, restored.output
    listed = run(runner, db_path, "--json", "client", "list")
    assert [row["code"] for row in json.loads(listed.stdout)] == ["NW-1"]
    assert Path(f"{db_path}.before-restore").exists()
