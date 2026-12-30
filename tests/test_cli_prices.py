"""Price lists through the command line: agree a price, then see it billed."""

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


def _seed(db_path: Path) -> None:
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
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'received', ?, ?)
        """,
        (_identifier("smp", b"\x05"), _identifier("clt", b"\x01"), now, now),
    )
    database.close()


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def test_a_negotiated_price_reaches_the_invoice(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)

    agreed = _run(
        runner,
        db_path,
        "--json",
        "price",
        "set",
        "--client",
        "NW-1",
        "--name",
        "2026 rates",
        "--from",
        "2026-01-01",
        "--method",
        "IC-NO3",
        "--analyte",
        "NO3",
        "--amount",
        "18.00",
    )
    assert agreed.exit_code == 0, agreed.output
    assert json.loads(agreed.stdout)["price_cents"] == 1800

    listed = _run(runner, db_path, "price", "list", "--client", "NW-1")
    assert listed.exit_code == 0, listed.output
    assert "2026 rates" in listed.output
    assert "1800" in listed.output

    database = Database(db_path, CLOCK).open()
    row = database.query_one("SELECT id FROM method_analytes")
    assert row is not None
    method_analyte = str(row["id"])
    database.close()

    ordered = _run(
        runner,
        db_path,
        "--json",
        "test",
        "order",
        "NW-0001",
        "--method-analyte",
        method_analyte,
    )
    assert ordered.exit_code == 0, ordered.output
    assert json.loads(ordered.stdout)["price_cents"] == 1800

    database = Database(db_path, CLOCK).open()
    database.execute("UPDATE sample_tests SET status = 'released'")
    seed_release(database, json.loads(ordered.stdout)["id"])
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
    assert json.loads(built.stdout)["total_cents"] == 1890


def test_client_status_is_enforced_through_the_cli(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    _seed(db_path)
    put_on_hold = _run(runner, db_path, "--json", "client", "status", "NW-1", "--set", "on_hold")
    assert put_on_hold.exit_code == 0, put_on_hold.output
    assert json.loads(put_on_hold.stdout)["status"] == "on_hold"

    database = Database(db_path, CLOCK).open()
    row = database.query_one("SELECT id FROM method_analytes")
    assert row is not None
    method_analyte = str(row["id"])
    database.close()

    refused = _run(runner, db_path, "test", "order", "NW-0001", "--method-analyte", method_analyte)
    assert refused.exit_code != 0
    assert "on hold" in refused.output
