"""How the controls came out on each instrument."""

from __future__ import annotations

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL
from specima.store.db import Database
from specima.store.instrument_qc import instrument_qc


def _instrument(database: Database, code: str) -> str:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES (?, ?, ?, 'active', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """,
        (f"ins-{code}", code, f"{code} unit"),
    )
    return f"ins-{code}"


def _run_with_control(database: Database, index: int, instrument: str, verdict: str) -> None:
    day = f"2026-03-{index + 1:02d}"
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, instrument_id, analyst, status, created_at,
                          updated_at)
        VALUES (?, ?, ?, ?, 'hala', 'completed', ?, ?)
        """,
        (
            f"run-iq-{index}",
            f"R-IQ{index}",
            METHOD,
            instrument,
            f"{day}T08:00:00Z",
            f"{day}T12:00:00Z",
        ),
    )
    database.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict)
        VALUES (?, ?, ?, ?, '10.0', ?, 'hala', ?)
        """,
        (
            f"qc-iq-{index}",
            f"run-iq-{index}",
            QC_MATERIAL,
            METHOD_ANALYTE,
            f"{day}T09:00:00Z",
            verdict,
        ),
    )


def test_the_verdicts_are_read_per_instrument(database: Database) -> None:
    first = _instrument(database, "IC-1")
    second = _instrument(database, "IC-2")
    _run_with_control(database, 1, first, "pass")
    _run_with_control(database, 2, first, "fail")
    _run_with_control(database, 3, second, "pass")
    rows = instrument_qc(database, since="2026-03-01", until="2026-03-31")
    assert [row["instrument"] for row in rows] == ["IC-1", "IC-2"]
    assert rows[0]["controls"] == 2
    assert rows[0]["failed"] == 1
    assert rows[0]["off_target_bp"] == 5000
    assert rows[1]["off_target_bp"] == 0


def test_a_window_with_no_control_is_empty(database: Database) -> None:
    assert instrument_qc(database, since="2026-09-01", until="2026-09-30") == []
