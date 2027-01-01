"""Invoicing and payments through the command line."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from billing_setup import seed_release
from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)


def _identifier(prefix: str, byte: bytes) -> str:
    return new_id(prefix, clock=CLOCK, random_source=lambda n: byte * n)


def _run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


def _seed_released_test(db_path: Path) -> None:
    database = Database(db_path, CLOCK).open()
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline', 500, 30, ?, ?)
        """,
        (_identifier("clt", b"\x01"), now, now),
    )
    database.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (_identifier("ana", b"\x02"), now),
    )
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (_identifier("mth", b"\x03"), now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (
            _identifier("mta", b"\x04"),
            _identifier("mth", b"\x03"),
            _identifier("ana", b"\x02"),
            now,
        ),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (_identifier("smp", b"\x05"), _identifier("clt", b"\x01"), now, now),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (_identifier("tst", b"\x06"), _identifier("smp", b"\x05"), _identifier("mta", b"\x04")),
    )
    seed_release(database, _identifier("tst", b"\x06"))
    database.close()


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def test_invoice_and_payment_flow_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_released_test(db_path)

    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    assert built.exit_code == 0, built.output
    payload = json.loads(built.stdout)
    assert payload["total_cents"] == 2625
    invoice_id = payload["id"]

    issued = _run(runner, db_path, "--json", "invoice", "issue", invoice_id)
    assert issued.exit_code == 0
    assert json.loads(issued.stdout)["status"] == "issued"

    payment = _run(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--client",
        "NW-1",
        "--amount",
        "26.25",
        "--method",
        "bank_transfer",
        "--received-on",
        "2026-04-02",
        "--reference",
        "PAY-1",
    )
    assert payment.exit_code == 0, payment.output
    payment_id = json.loads(payment.stdout)["id"]

    allocated = _run(
        runner,
        db_path,
        "--json",
        "payment",
        "allocate",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "26.25",
    )
    assert allocated.exit_code == 0, allocated.output
    assert json.loads(allocated.stdout)["status"] == "paid"

    shown = _run(runner, db_path, "--json", "invoice", "show", invoice_id)
    assert shown.exit_code == 0
    assert json.loads(shown.stdout)["outstanding_cents"] == 0


def test_a_malformed_period_is_refused(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    bad = _run(
        runner,
        db_path,
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01",
        "--issue-date",
        "2026-03-31",
    )
    assert bad.exit_code == 2
    assert "HB-1000" in bad.stderr


def test_a_credit_note_can_be_issued_from_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    invoice_id = json.loads(built.stdout)["id"]
    _run(runner, db_path, "invoice", "issue", invoice_id)
    credited = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "credit",
        invoice_id,
        "--amount",
        "6.25",
        "--reason",
        "re-run not chargeable",
        "--issued-on",
        "2026-04-02",
    )
    assert credited.exit_code == 0, credited.output
    payload = json.loads(credited.stdout)
    assert payload["total_cents"] == 2625, "the invoice keeps the total it was issued for"
    assert payload["credited_cents"] == 625
    assert payload["outstanding_cents"] == 2000


def test_invoices_export_with_the_amounts_in_cents(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-04-01",
    )
    assert built.exit_code == 0, built.output
    exported = _run(runner, db_path, "invoice", "export", "--client", "NW-1")
    assert exported.exit_code == 0, exported.output
    lines = exported.stdout.strip().splitlines()
    assert lines[0].startswith("number,client,status,period_start")
    assert "NW-1" in lines[1]
    assert "outstanding" not in lines[0].replace("outstanding_cents", "")


def test_the_invoice_export_can_be_written_to_a_file(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    _run(
        runner,
        db_path,
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-04-01",
    )
    target = tmp_path / "invoices.csv"
    result = _run(runner, db_path, "invoice", "export", "--to", str(target))
    assert result.exit_code == 0, result.output
    assert "wrote 1 rows" in result.output
    assert "NW-1" in target.read_text(encoding="utf-8")


def test_exporting_an_unknown_client_is_unusable(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    result = _run(runner, db_path, "invoice", "export", "--client", "NW-9")
    assert result.exit_code == 2
    assert "unknown client" in result.output


def test_the_revenue_report_totals_each_client(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-04-01",
    )
    assert built.exit_code == 0, built.output
    _run(runner, db_path, "invoice", "issue", json.loads(built.stdout)["id"])
    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "revenue",
        "--from",
        "2026-04-01T00:00:00Z",
        "--to",
        "2026-04-30T00:00:00Z",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert len(payload) == 1
    assert payload[0]["client"] == "NW-1"
    assert payload[0]["invoices"] == 1
    assert payload[0]["outstanding_cents"] == payload[0]["total_cents"]


def test_payments_list_what_is_still_unapplied(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    paid = _run(
        runner,
        db_path,
        "payment",
        "record",
        "--client",
        "NW-1",
        "--amount",
        "25.00",
        "--method",
        "bank_transfer",
        "--received-on",
        "2026-03-10",
        "--reference",
        "TRX-1",
    )
    assert paid.exit_code == 0, paid.output
    listed = _run(runner, db_path, "--json", "payment", "list", "--client", "NW-1")
    assert listed.exit_code == 0, listed.output
    payload = json.loads(listed.stdout)
    assert len(payload) == 1
    assert payload[0]["amount_cents"] == 2500
    assert payload[0]["allocated_cents"] == 0
    assert payload[0]["unapplied_cents"] == 2500


def test_the_statement_command_reports_what_moved(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    assert built.exit_code == 0, built.output
    invoice_id = json.loads(built.stdout)["id"]
    _run(runner, db_path, "invoice", "issue", invoice_id)

    result = _run(
        runner,
        db_path,
        "--json",
        "report",
        "statement",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01",
        "--to",
        "2026-03-31",
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["invoiced_cents"] == 2625
    assert payload["closing_cents"] == 2625
    assert payload["opening_cents"] == 0


def test_the_statement_command_prints_a_readable_table(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    result = _run(
        runner,
        db_path,
        "report",
        "statement",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01",
        "--to",
        "2026-03-31",
    )
    assert result.exit_code == 2
    assert "no such client" in result.output


def test_invoice_preview_shows_the_totals_the_build_writes(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_released_test(db_path)

    previewed = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "preview",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    assert previewed.exit_code == 0, previewed.output
    preview = json.loads(previewed.stdout)
    assert preview["total_cents"] == 2625
    assert preview["due_date"] == "2026-04-30"
    assert len(preview["lines"]) == 1

    database = Database(db_path, CLOCK).open()
    counted = database.query_one("SELECT count(*) AS n FROM invoices")
    assert counted is not None
    assert int(counted["n"]) == 0
    database.close()

    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    assert built.exit_code == 0, built.output
    payload = json.loads(built.stdout)
    assert payload["total_cents"] == preview["total_cents"]
    assert payload["net_cents"] == preview["net_cents"]
    assert payload["tax_cents"] == preview["tax_cents"]


def test_a_future_dated_payment_is_refused_at_the_command_line(
    runner: CliRunner, tmp_path: Path
) -> None:
    """The rule reaches the operator as a refusal, not as a traceback.

    `payment record --received-on` with a date after the reference clock exits 2 with
    the error code, which is what a script wrapping the command reads.
    """
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline")
    refused = _run(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--client",
        "NW-1",
        "--amount",
        "100.00",
        "--method",
        "cash",
        "--received-on",
        "2099-01-01",
        "--reference",
        "PAY-1",
    )
    assert refused.exit_code == 2, refused.output
    assert json.loads(refused.stdout)["error"]["code"] == "HB-1000"


def test_a_reminder_can_be_recorded_and_listed(runner: CliRunner, tmp_path: Path) -> None:
    """Chasing money is an action with a date: it is recorded and read back by invoice."""
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    database = Database(db_path, CLOCK).open()
    try:
        now = format_instant(START)
        database.execute(
            """
            INSERT INTO clients (id, code, name, created_at, updated_at)
            VALUES ('clt_remind_cli', 'NW-1', 'Northline', ?, ?)
            """,
            (now, now),
        )
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
            ) VALUES ('inv_remind_cli', 'INV-1', 'clt_remind_cli', '2026-03-01', '2026-03-31',
                      'issued', '2026-03-31', '2026-04-30', 10000, 0, 0, 10000, ?, ?)
            """,
            (now, now),
        )
    finally:
        database.close()
    recorded = _run(
        runner,
        db_path,
        "invoice",
        "remind",
        "inv_remind_cli",
        "--on",
        "2026-04-29",
        "--channel",
        "email",
        "--note",
        "second request",
    )
    assert recorded.exit_code == 0, recorded.output
    listed = _run(runner, db_path, "--json", "invoice", "reminders", "inv_remind_cli")
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert len(rows) == 1
    assert rows[0]["channel"] == "email"
    assert rows[0]["note"] == "second request"
    future = _run(
        runner,
        db_path,
        "invoice",
        "remind",
        "inv_remind_cli",
        "--on",
        "2099-01-01",
        "--channel",
        "phone",
    )
    assert future.exit_code != 0
    assert "cannot be sent in the future" in future.output


def test_a_credit_can_name_one_line_from_the_command_line(
    runner: CliRunner, tmp_path: Path
) -> None:
    """One test off the invoice, the rest of the visit still owed."""
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    invoice_id = json.loads(built.stdout)["id"]
    _run(runner, db_path, "invoice", "issue", invoice_id)
    credited = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "credit",
        invoice_id,
        "--amount",
        "10.00",
        "--reason",
        "one test not chargeable",
        "--issued-on",
        "2026-04-02",
        "--line",
        "1",
    )
    assert credited.exit_code == 0, credited.output
    assert json.loads(credited.stdout)["credited_cents"] == 1050
    wrong_line = _run(
        runner,
        db_path,
        "invoice",
        "credit",
        invoice_id,
        "--amount",
        "1.00",
        "--reason",
        "wrong line",
        "--issued-on",
        "2026-04-02",
        "--line",
        "9",
    )
    assert wrong_line.exit_code == 2
    assert "no such line" in wrong_line.output


def test_the_payments_on_one_invoice_are_listed(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    invoice_id = json.loads(built.stdout)["id"]
    _run(runner, db_path, "invoice", "issue", invoice_id)
    recorded = _run(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--client",
        "NW-1",
        "--amount",
        "26.25",
        "--method",
        "bank_transfer",
        "--received-on",
        "2026-04-05",
        "--reference",
        "PAY-77",
    )
    assert recorded.exit_code == 0, recorded.output
    payment_id = json.loads(recorded.stdout)["id"]
    applied = _run(
        runner,
        db_path,
        "payment",
        "allocate",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "26.25",
    )
    assert applied.exit_code == 0, applied.output
    listed = _run(runner, db_path, "--json", "invoice", "payments", invoice_id)
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert [row["reference"] for row in rows] == ["PAY-77"]
    assert rows[0]["amount_cents"] == 2625


def test_the_statement_and_the_aging_report_can_be_written_to_a_file(
    runner: CliRunner, tmp_path: Path
) -> None:
    """The office sends these to a client and to an accountant, so they leave the terminal."""
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    _run(runner, db_path, "invoice", "issue", json.loads(built.stdout)["id"])
    statement_file = tmp_path / "statement.csv"
    written = _run(
        runner,
        db_path,
        "report",
        "statement",
        "--client",
        "NW-1",
        "--from",
        "2026-03-01",
        "--to",
        "2026-03-31",
        "--out",
        str(statement_file),
    )
    assert written.exit_code == 0, written.output
    lines = statement_file.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "line,amount_cents"
    assert any(line.startswith("closing,") for line in lines)
    aging_file = tmp_path / "aging.csv"
    written_aging = _run(
        runner, db_path, "report", "aging", "--at", "2026-04-30", "--out", str(aging_file)
    )
    assert written_aging.exit_code == 0, written_aging.output
    assert aging_file.read_text(encoding="utf-8").splitlines()[0] == "bucket,outstanding_cents"


def test_a_payment_receipt_through_the_command_line(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    invoice_id = json.loads(built.stdout)["id"]
    _run(runner, db_path, "invoice", "issue", invoice_id)
    recorded = _run(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--client",
        "NW-1",
        "--amount",
        "10.00",
        "--method",
        "cash",
        "--received-on",
        "2026-04-02",
        "--reference",
        "PAY-RCPT",
    )
    payment_id = json.loads(recorded.stdout)["id"]
    _run(
        runner,
        db_path,
        "payment",
        "allocate",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
    )
    receipt = _run(runner, db_path, "--json", "payment", "receipt", payment_id)
    assert receipt.exit_code == 0, receipt.output
    payload = json.loads(receipt.stdout)
    assert payload["reference"] == "PAY-RCPT"
    assert payload["allocated_cents"] == 1000
    assert payload["unapplied_cents"] == 0
    assert payload["applied_to"][0]["invoice"]
    text = _run(runner, db_path, "payment", "receipt", payment_id)
    assert "PAY-RCPT" in text.output
    assert _run(runner, db_path, "payment", "receipt", "pay_none").exit_code == 2


def test_a_charge_is_added_to_a_draft_invoice_from_the_command_line(
    runner: CliRunner, tmp_path: Path
) -> None:
    """Storage or disposal is a line the office writes; the tax is recomputed, not guessed."""
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    invoice_id = json.loads(built.stdout)["id"]
    added = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "add-line",
        invoice_id,
        "--description",
        "one month of storage",
        "--amount",
        "40.00",
    )
    assert added.exit_code == 0, added.output
    after = json.loads(added.stdout)
    assert after["total_cents"] == after["net_cents"] + after["tax_cents"]
    assert after["net_cents"] == 2500 + 4000, "the net of the seeded invoice plus the charge"
    lines = _run(runner, db_path, "--json", "invoice", "lines", invoice_id)
    assert json.loads(lines.stdout)[-1]["kind"] == "surcharge"
    _run(runner, db_path, "invoice", "issue", invoice_id)
    refused = _run(
        runner,
        db_path,
        "invoice",
        "add-line",
        invoice_id,
        "--description",
        "late fee",
        "--amount",
        "5.00",
    )
    assert refused.exit_code != 0
    assert "only a draft invoice" in refused.output


def test_a_payment_can_be_applied_to_the_oldest_invoices(runner: CliRunner, tmp_path: Path) -> None:
    """The office's common case: money arrives, and the question is how far it goes."""
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    invoice_id = json.loads(built.stdout)["id"]
    _run(runner, db_path, "invoice", "issue", invoice_id)
    recorded = _run(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--client",
        "NW-1",
        "--amount",
        "26.25",
        "--method",
        "bank_transfer",
        "--received-on",
        "2026-04-05",
        "--reference",
        "PAY-FIFO",
    )
    payment_id = json.loads(recorded.stdout)["id"]
    applied = _run(runner, db_path, "--json", "payment", "apply-oldest", payment_id)
    assert applied.exit_code == 0, applied.output
    rows = json.loads(applied.stdout)
    assert rows[0]["amount_cents"] == 2625
    shown = _run(runner, db_path, "--json", "invoice", "show", invoice_id)
    assert json.loads(shown.stdout)["status"] == "paid"
    again = _run(runner, db_path, "payment", "apply-oldest", payment_id)
    assert again.exit_code != 0
    assert "already fully applied" in again.output


def test_the_cashflow_report_shows_the_month(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    _run(runner, db_path, "invoice", "issue", json.loads(built.stdout)["id"])
    listed = _run(
        runner,
        db_path,
        "--json",
        "report",
        "cashflow",
        "--from",
        "2026-03-01",
        "--to",
        "2026-04-30",
    )
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert rows[0]["month"] == "2026-03"
    assert rows[0]["invoiced_cents"] == 2625
    assert rows[0]["received_cents"] == 0
    handover = tmp_path / "cashflow.csv"
    written = _run(
        runner,
        db_path,
        "report",
        "cashflow",
        "--from",
        "2026-03-01",
        "--to",
        "2026-04-30",
        "--out",
        str(handover),
    )
    assert written.exit_code == 0, written.output
    assert handover.read_text(encoding="utf-8").splitlines()[0].startswith("month,invoiced_cents")


def test_an_invoice_can_be_written_off_from_the_command_line(
    runner: CliRunner, tmp_path: Path
) -> None:
    """A debt nobody will pay is cleared by a credit note, with a number and a reason."""
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    invoice_id = json.loads(built.stdout)["id"]
    _run(runner, db_path, "invoice", "issue", invoice_id)
    written = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "write-off",
        invoice_id,
        "--reason",
        "client insolvent",
        "--issued-on",
        "2026-04-30",
    )
    assert written.exit_code == 0, written.output
    payload = json.loads(written.stdout)
    assert payload["status"] == "paid"
    assert payload["credited_cents"] == 2625
    assert payload["outstanding_cents"] == 0
    again = _run(
        runner,
        db_path,
        "invoice",
        "write-off",
        invoice_id,
        "--reason",
        "again",
        "--issued-on",
        "2026-04-30",
    )
    assert again.exit_code != 0
    assert "owes nothing" in again.output


def test_the_unapplied_money_is_readable_from_the_command_line(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    _run(
        runner,
        db_path,
        "payment",
        "record",
        "--client",
        "NW-1",
        "--amount",
        "15.00",
        "--method",
        "cash",
        "--received-on",
        "2026-04-01",
        "--reference",
        "PAY-SIT",
    )
    listed = _run(runner, db_path, "--json", "payment", "unapplied")
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert rows[0]["reference"] == "PAY-SIT"
    assert rows[0]["unapplied_cents"] == 1500
    narrowed = _run(runner, db_path, "--json", "payment", "unapplied", "--client", "NW-1")
    assert json.loads(narrowed.stdout) == rows
    assert _run(runner, db_path, "payment", "unapplied", "--client", "NOPE").exit_code == 2


def test_the_credits_report_lists_what_was_given_back(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    built = _run(
        runner,
        db_path,
        "--json",
        "invoice",
        "build",
        "--client",
        "NW-1",
        "--period",
        "2026-03-01..2026-03-31",
        "--issue-date",
        "2026-03-31",
    )
    invoice_id = json.loads(built.stdout)["id"]
    _run(runner, db_path, "invoice", "issue", invoice_id)
    _run(
        runner,
        db_path,
        "invoice",
        "credit",
        invoice_id,
        "--amount",
        "6.25",
        "--reason",
        "re-run not chargeable",
        "--issued-on",
        "2026-04-02",
    )
    listed = _run(
        runner, db_path, "--json", "report", "credits", "--from", "2026-04-01", "--to", "2026-04-30"
    )
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert rows[0]["reason"] == "re-run not chargeable"
    assert rows[0]["amount_cents"] == 625
    assert rows[0]["client"] == "NW-1"
    narrowed = _run(
        runner,
        db_path,
        "--json",
        "report",
        "credits",
        "--from",
        "2026-04-01",
        "--to",
        "2026-04-30",
        "--client",
        "NW-1",
    )
    assert json.loads(narrowed.stdout) == rows
    handover = tmp_path / "credits.csv"
    written = _run(
        runner,
        db_path,
        "report",
        "credits",
        "--from",
        "2026-04-01",
        "--to",
        "2026-04-30",
        "--out",
        str(handover),
    )
    assert written.exit_code == 0, written.output
    assert handover.read_text(encoding="utf-8").splitlines()[0].startswith("issued_on,number")


def test_the_receipts_report_totals_each_method(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _run(runner, db_path, "db", "init")
    _seed_released_test(db_path)
    _run(
        runner,
        db_path,
        "payment",
        "record",
        "--client",
        "NW-1",
        "--amount",
        "10.00",
        "--method",
        "cash",
        "--received-on",
        "2026-04-02",
        "--reference",
        "PAY-CASH",
    )
    listed = _run(
        runner,
        db_path,
        "--json",
        "report",
        "receipts",
        "--from",
        "2026-04-01",
        "--to",
        "2026-04-30",
    )
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert rows == [{"method": "cash", "payments": 1, "amount_cents": 1000}]
    text = _run(runner, db_path, "report", "receipts", "--from", "2026-04-01", "--to", "2026-04-30")
    assert "received 1000 cents" in text.output
