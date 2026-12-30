"""What it costs to keep each instrument working, per test it carries.

Three rules carry the report: cost and work are read inside the same window, an instrument with cost
and no work shows its whole cost as the cost of a test, and an instrument with neither is a row of
zeroes rather than a missing row.
"""

from __future__ import annotations

from lab_setup import START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.instrument_cost import instrument_cost

NOW = format_instant(START)


def _instrument(database: Database, *, code: str, ident: str) -> None:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES (?, ?, ?, 'active', ?, ?)
        """,
        (ident, code, f"Instrument {code}", NOW, NOW),
    )


def _service(database: Database, *, ident: str, suffix: str, started: str, cost: int) -> None:
    database.execute(
        """
        INSERT INTO instrument_maintenance (
            id, instrument_id, started_on, reason, cost_cents, created_at
        ) VALUES (?, ?, ?, 'service', ?, ?)
        """,
        (f"mnt-{suffix}", ident, started, cost, NOW),
    )


def test_the_cost_per_test_divides_the_window_by_its_work(database: Database) -> None:
    _instrument(database, code="IC-1", ident="ins-ic-1")
    _service(database, ident="ins-ic-1", suffix="1", started="2026-02-10", cost=20_000)
    rows = instrument_cost(database, since="2026-02-01", until="2026-02-28")
    row = next(entry for entry in rows if entry["instrument"] == "IC-1")
    assert (row["services"], row["cost_cents"], row["tests"]) == (1, 20_000, 0)
    assert row["cost_per_test_cents"] == 20_000


def test_a_service_outside_the_window_is_not_counted(database: Database) -> None:
    _instrument(database, code="IC-2", ident="ins-ic-2")
    _service(database, ident="ins-ic-2", suffix="2", started="2026-05-10", cost=9_000)
    rows = instrument_cost(database, since="2026-02-01", until="2026-02-28")
    row = next(entry for entry in rows if entry["instrument"] == "IC-2")
    assert (row["services"], row["cost_cents"]) == (0, 0)
