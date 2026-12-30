"""Whether each client's share of the bench matches their share of the billing."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.effort_share import effort_share

NOW = format_instant(START)
OTHER = "clt-other"


def _client(database: Database, code: str, name: str) -> None:
    database.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (OTHER, code, name, NOW, NOW),
    )


def _work(database: Database, *, client: str, suffix: str, cents: int) -> None:
    sample = f"smp-es-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-03-05T08:00:00Z', 'released', ?, ?)
        """,
        (sample, f"S-ES{suffix}", client, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-05T08:00:00Z', '2026-03-07T08:00:00Z', ?, 0)
        """,
        (f"tst-es-{suffix}", sample, METHOD_ANALYTE, cents),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20', '2026-04-19', ?, 0,
                  0, ?, 0, ?, ?)
        """,
        (f"inv-es-{suffix}", f"INV-ES{suffix}", client, cents, cents, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'test', 'Nitrate', ?, 1, ?, ?)
        """,
        (f"inl-es-{suffix}", f"inv-es-{suffix}", f"tst-es-{suffix}", cents, cents),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _client(database, "SH-2", "Sharq Chemicals")
    _work(database, client=CLIENT, suffix="1", cents=1000)
    _work(database, client=OTHER, suffix="2", cents=9000)
    return database


def test_the_gap_is_the_money_share_minus_the_work_share(bench: Database) -> None:
    rows = effort_share(bench, since="2026-03-01", until="2026-03-31")
    assert [row["client"] for row in rows] == ["NW-1", "SH-2"]
    cheap, dear = rows
    assert (cheap["tests"], cheap["tests_share_bp"]) == (1, 5000)
    assert (cheap["billed_cents"], cheap["revenue_share_bp"]) == (1000, 1000)
    assert cheap["gap_bp"] == -4000
    assert dear["gap_bp"] == 4000


def test_a_client_with_work_and_no_invoice_reads_as_fully_subsidised(bench: Database) -> None:
    bench.execute("UPDATE invoices SET status = 'void' WHERE id = 'inv-es-1'")
    rows = effort_share(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["revenue_share_bp"] == 0
    assert rows[0]["gap_bp"] == -5000


def test_a_window_without_work_has_no_rows(bench: Database) -> None:
    assert effort_share(bench, since="2026-08-01", until="2026-08-31") == []


def test_the_report_can_be_read_for_one_client(bench: Database) -> None:
    rows = effort_share(bench, since="2026-03-01", until="2026-03-31", client_code="SH-2")
    assert len(rows) == 1
    assert rows[0]["client"] == "SH-2"
