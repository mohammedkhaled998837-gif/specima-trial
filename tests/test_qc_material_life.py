"""How much of the window each control lot covered, and how much of it is left."""

from __future__ import annotations

import pytest

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.qc_material_life import qc_material_life

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    for suffix, at in (("a", "2026-03-02T08:00:00Z"), ("b", "2026-03-12T08:00:00Z")):
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', ?, ?)
            """,
            (f"run-qml-{suffix}", f"R-QML-{suffix.upper()}", METHOD, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value,
                                    entered_at, entered_by, verdict)
            VALUES (?, ?, ?, ?, '10.0', ?, 'hala', 'pass')
            """,
            (f"qcr-qml-{suffix}", f"run-qml-{suffix}", QC_MATERIAL, METHOD_ANALYTE, at),
        )
    return database


def test_the_lot_carries_its_use_and_its_shelf_life(bench: Database) -> None:
    rows = qc_material_life(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["material"] == "QC-NORM"
    assert row["runs"] == 2
    assert row["controls"] == 2
    assert row["first_use"] == "2026-03-02"
    assert row["last_use"] == "2026-03-12"
    assert row["days_spanned"] == 10
    assert row["days_left"] == 275
    assert row["expired_in_window"] is False


def test_a_lot_that_expired_inside_the_window_is_marked(bench: Database) -> None:
    bench.execute("UPDATE qc_materials SET expiry_on = '2026-03-20' WHERE id = ?", (QC_MATERIAL,))
    rows = qc_material_life(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["expired_in_window"] is True
    assert rows[0]["days_left"] == -11


def test_a_lot_with_no_use_in_the_window_is_not_listed(bench: Database) -> None:
    assert qc_material_life(bench, since="2026-04-01", until="2026-04-30") == []
