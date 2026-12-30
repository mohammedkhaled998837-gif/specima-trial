"""How much of a method's hold window the work uses."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.db import Database
from specima.store.hold_usage import hold_usage


@pytest.fixture
def bench(database: Database) -> Database:
    plan = [
        ("smp-hu-1", "S-HU1", "2026-03-02", "2026-03-03"),
        ("smp-hu-2", "S-HU2", "2026-03-02", "2026-03-05"),
    ]
    for index, (sample_id, code, collected, entered) in enumerate(plan, start=1):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                                 updated_at)
            VALUES (?, ?, ?, 'soil', ?, 'resulted', ?, ?)
            """,
            (
                sample_id,
                code,
                CLIENT,
                f"{collected}T07:00:00Z",
                f"{collected}T07:00:00Z",
                f"{collected}T07:00:00Z",
            ),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'resulted', ?, ?, 3300, 0)
            """,
            (
                f"tst-hu-{index}",
                sample_id,
                METHOD_ANALYTE,
                f"{collected}T09:00:00Z",
                f"{entered}T21:00:00Z",
            ),
        )
        database.execute(
            """
            INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                                 entered_by, status, verified_at, verified_by)
            VALUES (?, ?, '1.0', 'none', 1, ?, 'hala', 'draft', NULL, NULL)
            """,
            (f"res-hu-{index}", f"tst-hu-{index}", f"{entered}T10:00:00Z"),
        )
    return database


def test_the_days_and_the_hold_are_averaged(bench: Database) -> None:
    rows = hold_usage(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["method"] == "IC-NO3"
    assert row["results"] == 2
    assert row["mean_days"] == 2.0
    assert row["hold_days"] == 2.0
    assert row["used_bp"] == 10_000
    assert row["over"] == 1


def test_a_window_with_no_results_is_empty(bench: Database) -> None:
    assert hold_usage(bench, since="2026-06-01", until="2026-06-30") == []
