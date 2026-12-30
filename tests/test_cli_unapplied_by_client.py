"""The unapplied-by-client command answers on screen and in a file."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _payment(database: Database, *, suffix: str, received: str, amount: int) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"REF-{suffix}",
            CLIENT,
            received,
            amount,
            NOW,
        ),
    )


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_an_empty_ledger_says_so(database: Database) -> None:
    result = _run(database, "report", "unapplied-by-client", "--at", "2026-10-31")
    assert result.exit_code == 0
    assert "no unapplied money" in result.output


def test_the_account_is_listed_with_its_money(database: Database) -> None:
    _payment(database, suffix="a", received="2026-10-01", amount=4_000)
    result = _run(database, "report", "unapplied-by-client", "--at", "2026-10-31")
    assert result.exit_code == 0
    assert "4000 cents unapplied" in result.output


def test_the_report_writes_a_file(database: Database, tmp_path: Path) -> None:
    target = tmp_path / "unapplied.csv"
    result = _run(
        database, "report", "unapplied-by-client", "--at", "2026-10-31", "--out", str(target)
    )
    assert result.exit_code == 0
    assert target.exists()


def test_a_negative_minimum_age_is_refused(database: Database) -> None:
    result = _run(
        database, "report", "unapplied-by-client", "--at", "2026-10-31", "--min-days", "-1"
    )
    assert result.exit_code != 0
