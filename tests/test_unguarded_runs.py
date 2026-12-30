"""The completed runs that carried no control at all."""

from __future__ import annotations

import pytest

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL
from specima.store.db import Database
from specima.store.unguarded_runs import unguarded_runs


@pytest.fixture
def bench(database: Database) -> Database:
    for index in (1, 2):
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', '2026-03-05T08:00:00Z', '2026-03-05T12:00:00Z')
            """,
            (f"run-ur-{index}", f"R-UR{index}", METHOD),
        )
    database.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict, rule)
        VALUES ('qc-ur-1', 'run-ur-1', ?, ?, '10.0', '2026-03-05T09:00:00Z', 'hala', 'pass',
                '1s')
        """,
        (QC_MATERIAL, METHOD_ANALYTE),
    )
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
        VALUES ('run-ur-3', 'R-UR3', ?, 'hala', 'running', '2026-03-05T10:00:00Z',
                '2026-03-05T10:00:00Z')
        """,
        (METHOD,),
    )
    return database


def test_only_finished_runs_are_counted(bench: Database) -> None:
    rows = unguarded_runs(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["runs"] == 2
    assert row["unguarded"] == 1
    assert row["unguarded_bp"] == 5000


def test_a_window_with_no_finished_run_is_empty(bench: Database) -> None:
    assert unguarded_runs(bench, since="2026-07-01", until="2026-07-31") == []
