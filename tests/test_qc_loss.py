"""What a failed run cost: the runs, the tests they carried and the money that did not land."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, QC_MATERIAL, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.qc_loss import qc_loss

NOW = format_instant(START)


def _ordered_test(database: Database, *, suffix: str, cents: int, status: str = "ordered") -> str:
    sample = f"smp-qc-{suffix}"
    test = f"tst-qc-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-03-10T08:00:00Z', 'in_testing', ?, ?)
        """,
        (sample, f"S-QC{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, '2026-03-10T09:00:00Z', '2026-03-12T09:00:00Z', ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, status, cents),
    )
    return test


def _failed_run(
    database: Database, *, run_id: str, tests: list[str], materials: list[str] | None = None
) -> None:
    database.execute(
        """
        INSERT INTO runs (
            id, code, method_id, analyst, status, started_at, created_at, updated_at
        ) VALUES (?, ?, ?, 'hala', 'completed', '2026-03-11T07:00:00Z', ?, ?)
        """,
        (run_id, run_id.upper(), METHOD, NOW, NOW),
    )
    for position, test in enumerate(tests, start=1):
        database.execute(
            "INSERT INTO run_tests (run_id, sample_test_id, position) VALUES (?, ?, ?)",
            (run_id, test, position),
        )
    for index, material in enumerate(materials or [QC_MATERIAL]):
        database.execute(
            """
            INSERT INTO qc_results (
                id, run_id, qc_material_id, method_analyte_id, value,
                entered_at, entered_by, verdict, rule
            ) VALUES (?, ?, ?, ?, '1.0', ?, 'hala', 'fail', ?)
            """,
            (f"{run_id}-q{index}", run_id, material, METHOD_ANALYTE, NOW, "1-3s"),
        )


@pytest.fixture
def bench(database: Database) -> Database:
    first = _ordered_test(database, suffix="1", cents=2500)
    second = _ordered_test(database, suffix="2", cents=1500)
    _failed_run(database, run_id="run-qc-1", tests=[first, second])
    return database


def test_the_failed_run_carries_its_tests_value(bench: Database) -> None:
    rows = qc_loss(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["method"] == "IC-NO3"
    assert rows[0]["runs"] == 1
    assert rows[0]["tests"] == 2
    assert rows[0]["value_cents"] == 4000
    assert rows[0]["per_run_cents"] == 4000


def test_two_failed_controls_do_not_count_the_run_twice(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO qc_materials (id, code, lot, level, method_id, expiry_on, created_at)
        VALUES ('qcm-qc-2', 'QC-LOW', 'L-9', 'low', ?, '2026-12-31', ?)
        """,
        (METHOD, NOW),
    )
    third = _ordered_test(bench, suffix="3", cents=1000)
    _failed_run(bench, run_id="run-qc-2", tests=[third], materials=[QC_MATERIAL, "qcm-qc-2"])
    rows = qc_loss(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["runs"] == 2
    assert rows[0]["tests"] == 3
    assert rows[0]["value_cents"] == 5000


def test_a_cancelled_test_was_not_lost_work(bench: Database) -> None:
    cancelled = _ordered_test(bench, suffix="4", cents=900, status="cancelled")
    _failed_run(bench, run_id="run-qc-3", tests=[cancelled])
    rows = qc_loss(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["value_cents"] == 4000


def test_a_window_without_runs_has_no_rows(bench: Database) -> None:
    assert qc_loss(bench, since="2026-06-01", until="2026-06-30") == []
