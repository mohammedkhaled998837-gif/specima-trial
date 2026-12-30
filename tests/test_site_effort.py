"""Which monitoring sites carry more of the bench than they bill for."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.site_effort import site_effort

NOW = format_instant(START)


def _site(database: Database, *, suffix: str, code: str) -> str:
    site = f"sit-se-{suffix}"
    database.execute(
        """
        INSERT INTO sites (id, client_id, code, name, matrix, created_at)
        VALUES (?, ?, ?, ?, 'groundwater', ?)
        """,
        (site, CLIENT, code, f"{code} site", NOW),
    )
    return site


def _received(database: Database, *, suffix: str, site: str, cents: int) -> None:
    sample = f"smp-se-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, site_id, matrix, collected_at, received_at, status, created_at,
            updated_at
        ) VALUES (?, ?, ?, ?, 'groundwater', '2026-03-02T07:00:00Z', '2026-03-02T09:00:00Z',
                  'released', ?, ?)
        """,
        (sample, f"S-SE{suffix}", CLIENT, site, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-02T09:00:00Z', '2026-03-05T09:00:00Z', ?, 0)
        """,
        (f"tst-se-{suffix}", sample, METHOD_ANALYTE, cents),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20', '2026-04-19', ?, 0,
                  0, ?, 0, ?, ?)
        """,
        (f"inv-se-{suffix}", f"INV-SE{suffix}", CLIENT, cents, cents, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'test', 'Nitrate', ?, 1, ?, ?)
        """,
        (f"inl-se-{suffix}", f"inv-se-{suffix}", f"tst-se-{suffix}", cents, cents),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    quiet = _site(database, suffix="1", code="BH-1")
    busy = _site(database, suffix="2", code="WW-2")
    _received(database, suffix="1", site=quiet, cents=9000)
    _received(database, suffix="2", site=busy, cents=1000)
    return database


def test_the_gap_is_the_money_share_minus_the_sample_share(bench: Database) -> None:
    rows = site_effort(bench, since="2026-03-01", until="2026-03-31")
    assert [row["site"] for row in rows] == ["WW-2", "BH-1"]
    busy, quiet = rows
    assert (busy["samples"], busy["samples_share_bp"]) == (1, 5000)
    assert busy["gap_bp"] == -4000
    assert quiet["gap_bp"] == 4000


def test_a_site_that_sent_nothing_still_shows_its_billing(bench: Database) -> None:
    bench.execute("DELETE FROM samples WHERE site_id = 'sit-se-2'")
    rows = site_effort(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["site"] == "BH-1"
    assert rows[0]["gap_bp"] == 0


def test_a_window_without_work_has_no_rows(bench: Database) -> None:
    assert site_effort(bench, since="2026-08-01", until="2026-08-31") == []


def test_the_report_can_be_read_for_one_client(bench: Database) -> None:
    rows = site_effort(bench, since="2026-03-01", until="2026-03-31", client_code="NW-1")
    assert len(rows) == 2
