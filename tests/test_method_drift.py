"""Which methods are taking a bigger share of the bench."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, _second_analyte
from specima.store.db import Database
from specima.store.method_drift import method_drift


@pytest.fixture
def bench(database: Database) -> Database:
    other = _second_analyte(database)
    plan = [
        ("smp-md-1", "S-MD1", METHOD_ANALYTE, "2026-03-05"),
        ("smp-md-2", "S-MD2", METHOD_ANALYTE, "2026-03-06"),
        ("smp-md-3", "S-MD3", METHOD_ANALYTE, "2026-03-07"),
        ("smp-md-4", "S-MD4", other, "2026-02-05"),
    ]
    for index, (sample_id, code, method_analyte, day) in enumerate(plan, start=1):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                                 updated_at)
            VALUES (?, ?, ?, 'soil', ?, 'in_testing', ?, ?)
            """,
            (sample_id, code, CLIENT, f"{day}T07:00:00Z", f"{day}T07:00:00Z", f"{day}T07:00:00Z"),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'ordered', ?, ?, 3300, 0)
            """,
            (f"tst-md-{index}", sample_id, method_analyte, f"{day}T09:00:00Z", f"{day}T21:00:00Z"),
        )
    return database


def test_the_share_is_compared_with_the_period_before(bench: Database) -> None:
    rows = method_drift(bench, since="2026-03-01", until="2026-03-31")
    by_method = {row["method"]: row for row in rows}
    assert by_method["IC-NO3"]["tests"] == 3
    assert by_method["IC-NO3"]["prior_tests"] == 0
    assert by_method["IC-NO3"]["share_bp"] == 10_000
    assert by_method["IC-NO2"]["prior_tests"] == 1
    assert by_method["IC-NO2"]["prior_share_bp"] == 10_000
    assert by_method["IC-NO2"]["change_bp"] == -10_000


def test_the_biggest_riser_comes_first(bench: Database) -> None:
    rows = method_drift(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["method"] == "IC-NO3"


def test_a_window_with_no_tests_is_empty(bench: Database) -> None:
    assert method_drift(bench, since="2026-09-01", until="2026-09-30") == []
