"""Quotes through the command line: price, send, answer, expire."""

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


def _run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


def _seed_catalog(db_path: Path) -> None:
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
    database.close()


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def test_a_quote_is_priced_sent_and_accepted_through_the_cli(
    runner: CliRunner, tmp_path: Path
) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)

    created = _run(
        runner,
        db_path,
        "--json",
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2026-04-14",
        "--item",
        "IC-NO3/NO3:2",
    )
    assert created.exit_code == 0, created.output
    payload = json.loads(created.stdout)
    assert payload["number"] == "QT-2026-00001"
    assert payload["total_cents"] == 5250
    quote_id = payload["id"]

    sent = _run(runner, db_path, "--json", "quote", "send", quote_id)
    assert sent.exit_code == 0, sent.output
    assert json.loads(sent.stdout)["status"] == "sent"

    accepted = _run(runner, db_path, "--json", "quote", "accept", quote_id)
    assert accepted.exit_code == 0, accepted.output
    assert json.loads(accepted.stdout)["status"] == "accepted"


def test_a_quote_item_must_name_a_method_and_an_analyte(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    refused = _run(
        runner,
        db_path,
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2026-04-14",
        "--item",
        "NO3",
    )
    assert refused.exit_code != 0
    assert "METHOD/ANALYTE" in refused.output


def test_quote_show_prints_the_lines_and_the_total(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    created = _run(
        runner,
        db_path,
        "--json",
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2026-04-14",
        "--item",
        "IC-NO3/NO3:1",
    )
    quote_id = json.loads(created.stdout)["id"]
    shown = _run(runner, db_path, "quote", "show", quote_id)
    assert shown.exit_code == 0, shown.output
    assert "QT-2026-00001" in shown.output
    assert "IC-NO3/NO3 (mg/L)" in shown.output
    assert "2625" in shown.output


def test_quote_list_and_expire_close_a_stale_offer(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    created = _run(
        runner,
        db_path,
        "--json",
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2026-04-14",
        "--item",
        "IC-NO3/NO3:1",
    )
    quote_id = json.loads(created.stdout)["id"]
    assert _run(runner, db_path, "quote", "send", quote_id).exit_code == 0

    listed = _run(runner, db_path, "quote", "list", "--client", "NW-1")
    assert listed.exit_code == 0, listed.output
    assert "QT-2026-00001" in listed.output
    assert "sent" in listed.output

    expired = _run(runner, db_path, "quote", "expire", "--as-of", "2026-05-01")
    assert expired.exit_code == 0, expired.output
    assert "expired" in expired.output

    after = _run(runner, db_path, "--json", "quote", "show", quote_id)
    assert json.loads(after.stdout)["status"] == "expired"


def test_a_declined_quote_keeps_its_reason(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    created = _run(
        runner,
        db_path,
        "--json",
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2026-04-14",
        "--item",
        "IC-NO3/NO3:1",
    )
    quote_id = json.loads(created.stdout)["id"]
    assert _run(runner, db_path, "quote", "send", quote_id).exit_code == 0
    declined = _run(runner, db_path, "--json", "quote", "decline", quote_id, "--reason", "budget")
    assert declined.exit_code == 0, declined.output
    assert json.loads(declined.stdout)["status"] == "declined"


def test_an_accepted_quote_orders_its_tests_on_a_sample(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    database = Database(db_path, CLOCK).open()
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'received', ?, ?)
        """,
        (
            _identifier("smp", b"\x05"),
            _identifier("clt", b"\x01"),
            format_instant(START),
            format_instant(START),
        ),
    )
    database.close()

    created = _run(
        runner,
        db_path,
        "--json",
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2099-01-01",
        "--item",
        "IC-NO3/NO3:1",
    )
    quote_id = json.loads(created.stdout)["id"]
    assert _run(runner, db_path, "quote", "send", quote_id).exit_code == 0
    assert _run(runner, db_path, "quote", "accept", quote_id).exit_code == 0

    ordered = _run(runner, db_path, "--json", "quote", "order", quote_id, "--sample", "NW-0001")
    assert ordered.exit_code == 0, ordered.output
    assert len(json.loads(ordered.stdout)["tests"]) == 1

    database = Database(db_path, CLOCK).open()
    row = database.query_one("SELECT price_cents, quote_id FROM sample_tests")
    assert row is not None
    assert row["price_cents"] == 2500
    assert row["quote_id"] == quote_id
    database.close()


def test_a_draft_quote_is_not_ordered_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed_catalog(db_path)
    database = Database(db_path, CLOCK).open()
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'received', ?, ?)
        """,
        (
            _identifier("smp", b"\x05"),
            _identifier("clt", b"\x01"),
            format_instant(START),
            format_instant(START),
        ),
    )
    database.close()
    created = _run(
        runner,
        db_path,
        "--json",
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2026-04-14",
        "--item",
        "IC-NO3/NO3:1",
    )
    quote_id = json.loads(created.stdout)["id"]
    refused = _run(runner, db_path, "quote", "order", quote_id, "--sample", "NW-0001")
    assert refused.exit_code != 0
    assert "accepted" in refused.output


def test_an_accepted_quote_is_billed_from_the_command_line(
    runner: CliRunner, tmp_path: Path
) -> None:
    """The path a client's acceptance takes: quote, accept, invoice, all from the CLI."""
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    database = Database(db_path, CLOCK).open()
    try:
        now = format_instant(START)
        database.execute(
            """
            INSERT INTO clients (
                id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
            ) VALUES ('clt_quote_cli', 'NW-1', 'Northline', 500, 30, ?, ?)
            """,
            (now, now),
        )
        database.execute(
            """
            INSERT INTO analytes (id, code, name, default_unit, created_at)
            VALUES ('ana_quote_cli', 'NO3', 'Nitrate', 'mg/L', ?)
            """,
            (now,),
        )
        database.execute(
            """
            INSERT INTO methods (id, code, name, technique, created_at)
            VALUES ('mth_quote_cli', 'IC-NO3', 'IC nitrate', 'IC', ?)
            """,
            (now,),
        )
        database.execute(
            """
            INSERT INTO method_analytes (
                id, method_id, analyte_id, unit, detection_limit, reporting_limit,
                hold_hours, price_cents, created_at
            ) VALUES ('mta_quote_cli', 'mth_quote_cli', 'ana_quote_cli', 'mg/L', '0.5', '0.5',
                      48, 2500, ?)
            """,
            (now,),
        )
    finally:
        database.close()
    created = _run(
        runner,
        db_path,
        "--json",
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2026-04-14",
        "--item",
        "IC-NO3/NO3:2",
    )
    assert created.exit_code == 0, created.output
    quote_id = json.loads(created.stdout)["id"]
    _run(runner, db_path, "quote", "send", quote_id)
    _run(runner, db_path, "quote", "accept", quote_id)
    billed = _run(
        runner, db_path, "--json", "quote", "invoice", quote_id, "--issue-date", "2026-03-20"
    )
    assert billed.exit_code == 0, billed.output
    invoice = json.loads(billed.stdout)
    assert invoice["status"] == "draft"
    assert invoice["total_cents"] == 5250
    again = _run(runner, db_path, "quote", "invoice", quote_id, "--issue-date", "2026-03-21")
    assert again.exit_code != 0
    assert "already billed" in again.output


def test_the_lines_of_a_quoted_invoice_are_readable(runner: CliRunner, tmp_path: Path) -> None:
    """A draft invoice built from a quote has to show what it charged for."""
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    database = Database(db_path, CLOCK).open()
    try:
        now = format_instant(START)
        database.execute(
            """
            INSERT INTO clients (
                id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
            ) VALUES ('clt_lines_cli', 'NW-1', 'Northline', 0, 30, ?, ?)
            """,
            (now, now),
        )
        database.execute(
            """
            INSERT INTO analytes (id, code, name, default_unit, created_at)
            VALUES ('ana_lines_cli', 'NO3', 'Nitrate', 'mg/L', ?)
            """,
            (now,),
        )
        database.execute(
            """
            INSERT INTO methods (id, code, name, technique, created_at)
            VALUES ('mth_lines_cli', 'IC-NO3', 'IC nitrate', 'IC', ?)
            """,
            (now,),
        )
        database.execute(
            """
            INSERT INTO method_analytes (
                id, method_id, analyte_id, unit, detection_limit, reporting_limit,
                hold_hours, price_cents, created_at
            ) VALUES ('mta_lines_cli', 'mth_lines_cli', 'ana_lines_cli', 'mg/L', '0.5', '0.5',
                      48, 1000, ?)
            """,
            (now,),
        )
    finally:
        database.close()
    created = _run(
        runner,
        db_path,
        "--json",
        "quote",
        "create",
        "--client",
        "NW-1",
        "--issue-date",
        "2026-03-14",
        "--valid-until",
        "2026-04-14",
        "--item",
        "IC-NO3/NO3:3",
    )
    quote_id = json.loads(created.stdout)["id"]
    _run(runner, db_path, "quote", "send", quote_id)
    _run(runner, db_path, "quote", "accept", quote_id)
    billed = _run(
        runner, db_path, "--json", "quote", "invoice", quote_id, "--issue-date", "2026-03-20"
    )
    invoice_id = json.loads(billed.stdout)["id"]
    listed = _run(runner, db_path, "--json", "invoice", "lines", invoice_id)
    assert listed.exit_code == 0, listed.output
    rows = json.loads(listed.stdout)
    assert len(rows) == 1
    assert rows[0]["quantity"] == 3
    assert rows[0]["amount_cents"] == 3000
    assert _run(runner, db_path, "invoice", "lines", "inv_none").exit_code == 2
