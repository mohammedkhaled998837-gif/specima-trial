"""The tests that fall due while their own instrument is off the bench."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.outage_clash import outage_clash

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-oc-1', 'IC-7', 'Ion chromatograph', 'maintenance', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute("UPDATE methods SET instrument_id = 'ins-oc-1' WHERE id = ?", (METHOD,))
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-oc-1', 'S-OC1', ?, 'groundwater', '2026-03-14T07:00:00Z', 'in_testing',
                '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-oc-1', 'smp-oc-1', ?, 'ordered', '2026-03-14T08:00:00Z',
                '2026-03-20T07:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    return database


def _outage(database: Database, *, suffix: str, began: str, ended: str | None) -> None:
    database.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, ended_on, reason,
                                           cost_cents, vendor, created_at)
        VALUES (?, 'ins-oc-1', ?, ?, 'repair', 0, 'In-house', ?)
        """,
        (f"mnt-oc-{suffix}", began, ended, NOW),
    )


def test_a_test_due_inside_an_outage_is_reported(bench: Database) -> None:
    _outage(bench, suffix="a", began="2026-03-16", ended="2026-03-18")
    rows = outage_clash(bench, at="2026-03-14")
    assert len(rows) == 1
    row = rows[0]
    assert row["sample"] == "S-OC1"
    assert row["instrument"] == "IC-7"
    assert row["days_in_outage"] == 3
    assert row["days_left"] == 6


def test_an_outage_after_the_due_date_is_not_a_clash(bench: Database) -> None:
    _outage(bench, suffix="b", began="2026-03-25", ended="2026-03-27")
    assert outage_clash(bench, at="2026-03-14") == []


def test_an_open_outage_counts_to_the_due_date(bench: Database) -> None:
    _outage(bench, suffix="c", began="2026-03-19", ended=None)
    rows = outage_clash(bench, at="2026-03-14")
    assert rows[0]["days_in_outage"] == 2
    assert rows[0]["outage_to"] == "open"


def test_a_released_test_is_not_a_promise(bench: Database) -> None:
    _outage(bench, suffix="d", began="2026-03-16", ended="2026-03-18")
    bench.execute("UPDATE sample_tests SET status = 'released'")
    assert outage_clash(bench, at="2026-03-14") == []


def test_the_worst_squeeze_comes_first(bench: Database) -> None:
    _outage(bench, suffix="e", began="2026-03-19", ended="2026-03-19")
    _outage(bench, suffix="f", began="2026-03-15", ended="2026-03-18")
    rows = outage_clash(bench, at="2026-03-14")
    assert [row["days_in_outage"] for row in rows] == [4, 1]
