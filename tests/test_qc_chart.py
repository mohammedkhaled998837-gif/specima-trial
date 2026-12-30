"""Every control point against the limits that were in force on its own day."""

from __future__ import annotations

import pytest

from lab_setup import CONTROL_LIMIT, METHOD, METHOD_ANALYTE, QC_MATERIAL, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.qc_chart import qc_chart

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    for suffix in ("a", "b", "c"):
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', ?, ?)
            """,
            (f"run-qcc-{suffix}", f"R-QCC-{suffix.upper()}", METHOD, NOW, NOW),
        )
    for suffix, at, value in (
        ("a", "2026-03-14T08:00:00Z", "10.5"),
        ("b", "2026-03-14T09:00:00Z", "12.5"),
        ("c", "2026-03-14T10:00:00Z", "14"),
    ):
        database.execute(
            """
            INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value,
                                    entered_at, entered_by, verdict)
            VALUES (?, ?, ?, ?, ?, ?, 'hala', 'pass')
            """,
            (f"qcr-qcc-{suffix}", f"run-qcc-{suffix}", QC_MATERIAL, METHOD_ANALYTE, value, at),
        )
    return database


def test_each_point_carries_its_distance_from_the_mean(bench: Database) -> None:
    rows = qc_chart(bench, since="2026-03-01", until="2026-03-31", material=None, analyte=None)
    assert [row["z_bp"] for row in rows] == [50, 250, 400]
    assert [row["flag"] for row in rows] == ["", "warn", "fail"]
    assert rows[0]["mean"] == "10.0"
    assert rows[0]["sd"] == "1.0"


def test_a_newer_limit_judges_only_the_points_after_it(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO control_limits (id, qc_material_id, method_analyte_id, mean_value, sd_value,
                                    effective_from, created_at)
        VALUES ('ctl-qcc-2', ?, ?, '20', '2', '2026-03-15', ?)
        """,
        (QC_MATERIAL, METHOD_ANALYTE, NOW),
    )
    bench.execute(
        """
        INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
        VALUES ('run-qcc-d', 'R-QCC-D', ?, 'hala', 'completed', ?, ?)
        """,
        (METHOD, NOW, NOW),
    )
    bench.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict)
        VALUES ('qcr-qcc-d', 'run-qcc-d', ?, ?, '21', '2026-03-16T08:00:00Z', 'hala', 'pass')
        """,
        (QC_MATERIAL, METHOD_ANALYTE),
    )
    rows = qc_chart(bench, since="2026-03-01", until="2026-03-31", material=None, analyte=None)
    assert rows[-1]["z_bp"] == 50
    assert rows[0]["z_bp"] == 50


def test_the_chart_can_be_narrowed_to_one_material_and_analyte(bench: Database) -> None:
    code = bench.query_one("SELECT code FROM qc_materials WHERE id = ?", (QC_MATERIAL,))
    assert code is not None
    rows = qc_chart(
        bench, since="2026-03-01", until="2026-03-31", material=str(code["code"]), analyte=None
    )
    assert len(rows) == 3
    none = qc_chart(bench, since="2026-03-01", until="2026-03-31", material="QC-NOPE", analyte=None)
    assert none == []


def test_a_limit_with_no_spread_cannot_be_charted(bench: Database) -> None:
    bench.execute("UPDATE control_limits SET sd_value = '0' WHERE id = ?", (CONTROL_LIMIT,))
    rows = qc_chart(bench, since="2026-03-01", until="2026-03-31", material=None, analyte=None)
    assert rows[0]["z_bp"] is None
    assert rows[0]["flag"] == ""
