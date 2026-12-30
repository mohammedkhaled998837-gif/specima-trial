"""What the overdue book is worth less than it says.

The test that matters is that the provision is the aging buckets at the rates, so the two reports
can never tell an accountant different stories about the same book.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.money_reports import (
    aging,
    credit_age,
)
from specima.store.provision import provision, provision_movement

START = datetime(2026, 8, 20, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
NOW = format_instant(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    handle.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    yield handle
    handle.close()


def _invoice(database: Database, *, suffix: str, due: str, cents: int) -> None:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-06-01', '2026-06-30', 'issued', '2026-06-30', ?,
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, due, cents, cents, NOW, NOW),
    )


def test_the_provision_is_the_aging_book_at_the_rates(database: Database) -> None:
    _invoice(database, suffix="a", due="2026-08-25", cents=10_000)
    _invoice(database, suffix="b", due="2026-08-01", cents=4_000)
    result = provision(database, at="2026-08-20")
    buckets = {row["bucket"]: row for row in result["buckets"]}
    assert buckets["current"]["provision_cents"] == 0
    assert buckets["1-30"]["provision_cents"] == 40
    assert result["provision_cents"] == 40
    assert result["outstanding_cents"] == sum(
        int(row["outstanding_cents"]) for row in aging(database, at="2026-08-20")
    )


def test_a_rate_replaces_a_bucket_default(database: Database) -> None:
    _invoice(database, suffix="c", due="2026-08-01", cents=4_000)
    result = provision(database, at="2026-08-20", rates={"1-30": 5_000})
    assert result["provision_cents"] == 2_000


def test_an_unknown_bucket_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="unknown aging bucket"):
        provision(database, at="2026-08-20", rates={"0-7": 100})


def test_a_rate_above_a_hundred_percent_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="between 0 and 100"):
        provision(database, at="2026-08-20", rates={"1-30": 20_000})


def test_report_provision_runs_on_an_empty_database(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "lab.db")
    assert runner.invoke(main, ["--db", db_path, "db", "init"]).exit_code == 0
    result = runner.invoke(main, ["--db", db_path, "report", "provision", "--at", "2026-08-20"])
    assert result.exit_code == 0, result.output
    assert "provision 0 cents" in result.output


def _constant(seed: bytes) -> Any:
    """A random source that always returns the same bytes, for a stable id in a test."""

    def source(_: int) -> bytes:
        return seed

    return source


def test_credit_is_bucketed_by_how_long_it_has_been_held(database: Database) -> None:
    for suffix, day, cents in (("a", "2026-08-15", 1_000), ("b", "2026-06-01", 2_000)):
        seed: bytes = (suffix.encode() * 10)[:10]
        database.execute(
            """
            INSERT INTO payments (
                id, reference, client_id, received_on, amount_cents, method, status, created_at
            ) VALUES (?, ?, ?, ?, ?, 'cash', 'received', ?)
            """,
            (
                new_id(
                    "pay",
                    clock=CLOCK,
                    random_source=_constant(seed),
                ),
                f"PAY-{suffix}",
                CLIENT,
                day,
                cents,
                NOW,
            ),
        )
    rows = {row["bucket"]: row for row in credit_age(database, at="2026-08-20")}
    assert rows["0-30"]["unapplied_cents"] == 1_000
    assert rows["61-90"]["unapplied_cents"] == 2_000
    assert rows["90+"]["unapplied_cents"] == 0


def test_credit_from_after_the_day_asked_about_is_not_counted(database: Database) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, 'PAY-L', ?, '2026-08-19', 900, 'cash', 'received', ?)
        """,
        (new_id("pay", clock=CLOCK, random_source=lambda _: b"\x0b" * 10), CLIENT, NOW),
    )
    rows = credit_age(database, at="2026-08-01")
    assert sum(row["unapplied_cents"] for row in rows) == 0


def test_the_movement_is_the_book_aging_between_two_days(database: Database) -> None:
    _invoice(database, suffix="m", due="2026-08-01", cents=4_000)
    result = provision_movement(database, since="2026-08-02", until="2026-09-15")
    buckets = {row["bucket"]: row for row in result["buckets"]}
    assert buckets["1-30"]["opening_cents"] == 40
    assert buckets["31-60"]["closing_cents"] == 200
    assert buckets["1-30"]["movement_cents"] == -40
    assert result["movement_cents"] == result["closing_cents"] - result["opening_cents"]


def test_the_movement_of_an_empty_book_is_nothing(database: Database) -> None:
    result = provision_movement(database, since="2026-08-02", until="2026-09-15")
    assert result["opening_cents"] == 0
    assert result["closing_cents"] == 0
    assert result["movement_cents"] == 0


def test_a_window_that_ends_before_it_starts_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="ends before it starts"):
        provision_movement(database, since="2026-09-15", until="2026-08-02")
