"""Writing off an account as a set.

An account that goes under is written off as a set, so the tests that matter are that every open
invoice gets its own credit note, that a settled one is left alone, and that a dry run reports the
figure without writing anything.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.credit_notes import write_off_client
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, status: str, total: int) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', ?, '2026-02-01', '2026-03-01',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            lab_setup.CLIENT,
            status,
            total,
            total,
            NOW,
            NOW,
        ),
    )


def _write_off(database: Database, *, dry_run: bool = False) -> list[dict[str, object]]:
    return write_off_client(
        BillingRepository(database),
        actor="nour",
        client_code="nw-1",
        reason="account closed",
        issued_on="2026-03-14",
        dry_run=dry_run,
    )


def test_every_open_invoice_gets_its_own_credit_note(database: Database) -> None:
    _invoice(database, suffix="1", status="issued", total=10_000)
    _invoice(database, suffix="2", status="part_paid", total=5_000)
    rows = _write_off(database)
    assert [row["status"] for row in rows] == ["written off", "written off"]
    assert sum(int(str(row["outstanding_cents"])) for row in rows) == 15_000
    assert database.scalar("SELECT count(*) FROM credit_notes") == 2
    assert (
        database.scalar(
            "SELECT count(*) FROM invoices WHERE status = 'issued' OR status = 'part_paid'"
        )
        == 0
    )


def test_a_settled_invoice_is_left_alone(database: Database) -> None:
    _invoice(database, suffix="3", status="paid", total=10_000)
    assert _write_off(database) == []
    assert database.scalar("SELECT count(*) FROM credit_notes") == 0


def test_a_dry_run_reports_the_figure_and_writes_nothing(database: Database) -> None:
    _invoice(database, suffix="4", status="issued", total=7_000)
    rows = _write_off(database, dry_run=True)
    assert rows[0]["status"] == "would write off"
    assert rows[0]["outstanding_cents"] == 7_000
    assert database.scalar("SELECT count(*) FROM credit_notes") == 0
