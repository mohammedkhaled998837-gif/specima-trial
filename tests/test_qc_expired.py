"""The control results that were run on a material past its expiry date."""

from __future__ import annotations

import pytest

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL, START
from specima.clock import format_instant
from specima.errors import InputError
from specima.store.db import Database
from specima.store.qc_expired import qc_expired

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    for suffix, at in (("a", "2026-03-10T08:00:00Z"), ("b", "2026-03-20T08:00:00Z")):
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', ?, ?)
            """,
            (f"run-qce-{suffix}", f"R-QCE-{suffix.upper()}", METHOD, NOW, NOW),
        )
        database.execute(
            """
            INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value,
                                    entered_at, entered_by, verdict)
            VALUES (?, ?, ?, ?, '10.1', ?, 'hala', 'pass')
            """,
            (f"qcr-qce-{suffix}", f"run-qce-{suffix}", QC_MATERIAL, METHOD_ANALYTE, at),
        )
    database.execute(
        "UPDATE qc_materials SET expiry_on = '2026-03-15' WHERE id = ?", (QC_MATERIAL,)
    )
    return database


def test_a_result_entered_after_the_expiry_is_reported(bench: Database) -> None:
    rows = qc_expired(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["material"] == "QC-NORM"
    assert row["expiry_on"] == "2026-03-15"
    assert row["days_past"] == 5


def test_a_result_inside_the_lot_is_not_reported(bench: Database) -> None:
    assert qc_expired(bench, since="2026-03-01", until="2026-03-19") == []


def test_the_days_past_expiry_are_counted(bench: Database) -> None:
    bench.execute("UPDATE qc_materials SET expiry_on = '2026-03-17' WHERE id = ?", (QC_MATERIAL,))
    rows = qc_expired(bench, since="2026-03-01", until="2026-03-31")
    assert [row["days_past"] for row in rows] == [3]


def test_a_window_that_runs_backwards_is_refused(bench: Database) -> None:
    with pytest.raises(InputError):
        qc_expired(bench, since="2026-04-01", until="2026-03-01")
