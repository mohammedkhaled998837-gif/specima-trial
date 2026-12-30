"""What is left under an account's ceiling, asked before anything is drafted.

The check reads the same exposure the issue refusal compares, so the tests that matter are
that it agrees with the refusal, that no ceiling reads as unlimited rather than zero, and
that the command says which way it went.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.credit_limit import headroom
from specima.store.db import Database
from specima.store.migrations import apply_migrations

START = datetime(2026, 6, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)


def _seed(db_path: Path, *, limit: int | None) -> None:
    database = Database(db_path, CLOCK).open()
    apply_migrations(database)
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, credit_limit_cents,
            created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline', 0, 30, ?, ?, ?)
        """,
        (CLIENT, limit, now, now),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-1', ?, '2026-05-01', '2026-05-31', 'issued', '2026-05-31',
                  '2026-06-30', 4000, 0, 0, 4000, 0, ?, ?)
        """,
        (new_id("inv", clock=CLOCK, random_source=lambda n: b"\x02" * n), CLIENT, now, now),
    )
    database.close()


def test_no_ceiling_reads_as_unlimited(tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _seed(db_path, limit=None)
    database = Database(db_path, CLOCK).open()
    room = headroom(database, client_code="NW-1", at="2026-06-30")
    database.close()
    assert room["credit_limit_cents"] is None
    assert room["headroom_cents"] is None
    assert room["exposure_cents"] == 4_000


def test_the_headroom_is_the_ceiling_less_the_exposure(tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _seed(db_path, limit=10_000)
    database = Database(db_path, CLOCK).open()
    room = headroom(database, client_code="nw-1", at="2026-06-30")
    database.close()
    assert room["credit_limit_cents"] == 10_000
    assert room["exposure_cents"] == 4_000
    assert room["headroom_cents"] == 6_000


def test_the_command_says_whether_the_invoice_passes(tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _seed(db_path, limit=10_000)
    runner = CliRunner()
    under = runner.invoke(
        main, ["--db", str(db_path), "client", "credit-check", "NW-1", "--amount", "50.00"]
    )
    assert under.exit_code == 0, under.output
    assert "passes" in under.output
    over = runner.invoke(
        main, ["--db", str(db_path), "client", "credit-check", "NW-1", "--amount", "90.00"]
    )
    assert over.exit_code == 0, over.output
    assert "over the ceiling" in over.output


def test_the_json_carries_the_figures_behind_the_verdict(tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    _seed(db_path, limit=10_000)
    result = CliRunner().invoke(
        main,
        ["--db", str(db_path), "client", "credit-check", "NW-1", "--amount", "90.00", "--json"],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["exposure_cents"] == 4_000
    assert payload["headroom_cents"] == 6_000
    assert payload["invoice_cents"] == 9_000
    assert payload["over_by_cents"] == 3_000
