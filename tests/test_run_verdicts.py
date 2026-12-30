"""How the controls came out, method by method."""

from __future__ import annotations

import pytest

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.run_verdicts import run_verdicts

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    for suffix, verdict in (("a", "pass"), ("b", "warn"), ("c", "fail"), ("d", "pass")):
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', ?, ?)
            """,
            (f"run-rv-{suffix}", f"R-RV-{suffix.upper()}", METHOD, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value,
                                    entered_at, entered_by, verdict)
            VALUES (?, ?, ?, ?, '10.0', '2026-03-15T08:00:00Z', 'hala', ?)
            """,
            (f"qcr-rv-{suffix}", f"run-rv-{suffix}", QC_MATERIAL, METHOD_ANALYTE, verdict),
        )
    return database


def test_the_verdicts_are_counted_per_method(bench: Database) -> None:
    rows = run_verdicts(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["runs"] == 4
    assert row["controls"] == 4
    assert row["passed"] == 2
    assert row["warned"] == 1
    assert row["failed"] == 1


def test_the_shares_are_in_basis_points(bench: Database) -> None:
    rows = run_verdicts(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["warn_bp"] == 2500
    assert rows[0]["fail_bp"] == 2500


def test_a_window_with_no_control_is_empty(bench: Database) -> None:
    assert run_verdicts(bench, since="2026-05-01", until="2026-05-31") == []


def test_the_method_that_fails_most_comes_first(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
        VALUES ('run-rv-e', 'R-RV-E', ?, 'hala', 'completed', ?, ?)
        """,
        (METHOD, NOW, NOW),
    )
    bench.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict)
        VALUES ('qcr-rv-e', 'run-rv-e', ?, ?, '10.0', '2026-03-16T08:00:00Z', 'hala', 'fail')
        """,
        (QC_MATERIAL, METHOD_ANALYTE),
    )
    rows = run_verdicts(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["failed"] == 2
    assert rows[0]["fail_bp"] == 4000
