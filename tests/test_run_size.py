"""How many tests each run carries."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE
from specima.store.db import Database
from specima.store.run_size import run_size


@pytest.fixture
def bench(database: Database) -> Database:
    for index, day in ((1, "2026-03-05"), (2, "2026-03-06")):
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', ?, ?)
            """,
            (f"run-rs-{index}", f"R-RS{index}", METHOD, f"{day}T08:00:00Z", f"{day}T12:00:00Z"),
        )
    for index in (1, 2, 3):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                                 updated_at)
            VALUES (?, ?, ?, 'soil', '2026-03-04T07:00:00Z', 'resulted',
                    '2026-03-04T07:00:00Z', '2026-03-04T07:00:00Z')
            """,
            (f"smp-rs-{index}", f"S-RS{index}", CLIENT),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'resulted', '2026-03-04T09:00:00Z', '2026-03-09T09:00:00Z', 3300, 0)
            """,
            (f"tst-rs-{index}", f"smp-rs-{index}", METHOD_ANALYTE),
        )
    placements = [
        ("run-rs-1", "tst-rs-1", 1),
        ("run-rs-1", "tst-rs-2", 2),
        ("run-rs-2", "tst-rs-3", 1),
    ]
    for run_id, test_id, position in placements:
        database.execute(
            """
            INSERT INTO run_tests (run_id, sample_test_id, position, dilution_factor)
            VALUES (?, ?, ?, 1)
            """,
            (run_id, test_id, position),
        )
    return database


def test_the_runs_are_sized(bench: Database) -> None:
    rows = run_size(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["runs"] == 2
    assert row["tests"] == 3
    assert row["mean_tests"] == 1.5
    assert row["biggest"] == 2
    assert row["smallest"] == 1
    assert row["singles"] == 1


def test_a_window_with_no_runs_is_empty(bench: Database) -> None:
    assert run_size(bench, since="2026-06-01", until="2026-06-30") == []
