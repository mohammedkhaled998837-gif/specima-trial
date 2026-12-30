"""How many runs in a row a method's controls have warned."""

from __future__ import annotations

import pytest

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL
from specima.store.db import Database
from specima.store.qc_warn_streak import qc_warn_streak


@pytest.fixture
def bench(database: Database) -> Database:
    verdicts = ["pass", "warn", "warn", "warn", "pass", "fail"]
    for index, verdict in enumerate(verdicts, start=1):
        run_id = f"run-qws-{index}"
        day = f"2026-03-{index + 1:02d}"
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', ?, ?)
            """,
            (run_id, f"R-QWS{index}", METHOD, f"{day}T08:00:00Z", f"{day}T12:00:00Z"),
        )
        database.execute(
            """
            INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value,
                                    entered_at, entered_by, verdict, rule)
            VALUES (?, ?, ?, ?, '10.0', ?, 'hala', ?, '1s')
            """,
            (f"qc-qws-{index}", run_id, QC_MATERIAL, METHOD_ANALYTE, f"{day}T09:00:00Z", verdict),
        )
    return database


def test_the_streak_is_the_longest_run_of_non_passes(bench: Database) -> None:
    rows = qc_warn_streak(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["method"] == "IC-NO3"
    assert row["controls"] == 6
    assert row["warns"] == 3
    assert row["fails"] == 1
    assert row["longest_streak"] == 3


def test_a_window_with_no_controls_is_empty(bench: Database) -> None:
    assert qc_warn_streak(bench, since="2026-08-01", until="2026-08-31") == []
