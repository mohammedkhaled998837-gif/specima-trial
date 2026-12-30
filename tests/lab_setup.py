"""The database a store test works on, and the helpers that drive it.

Two test modules drive the same laboratory: one exercises ordered tests, runs,
controls and results, the other the sample's own lifecycle. They need the same
catalog, the same fixed clock and the same "drive one test to a released result"
helper, so those live here rather than in one of them. `tests/conftest.py` registers
the fixture, which is what makes it available to both.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.results import ResultRepository
from specima.store.runs import RunRepository
from specima.store.samples import SampleRepository
from specima.store.testing import TestRepository

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
COLLECTED = "2026-03-14T07:00:00Z"
CLIENT = new_id("clt", clock=FixedClock(START), random_source=lambda n: b"\x01" * n)
ANALYTE = new_id("ana", clock=FixedClock(START), random_source=lambda n: b"\x02" * n)
METHOD = new_id("mth", clock=FixedClock(START), random_source=lambda n: b"\x03" * n)
METHOD_ANALYTE = new_id("mta", clock=FixedClock(START), random_source=lambda n: b"\x04" * n)
QC_MATERIAL = new_id("qcm", clock=FixedClock(START), random_source=lambda n: b"\x05" * n)
CONTROL_LIMIT = new_id("ctl", clock=FixedClock(START), random_source=lambda n: b"\x06" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", FixedClock(START)).open()
    apply_migrations(handle)
    _seed_catalog(handle)
    yield handle
    handle.close()


def _seed_catalog(database: Database) -> None:
    now = format_instant(START)
    database.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (CLIENT, "NW-1", "Northline Water", now, now),
    )
    database.execute(
        "INSERT INTO analytes (id, code, name, default_unit, created_at) VALUES (?, ?, ?, ?, ?)",
        (ANALYTE, "NO3", "Nitrate", "mg/L", now),
    )
    database.execute(
        "INSERT INTO methods (id, code, name, technique, created_at) VALUES (?, ?, ?, ?, ?)",
        (METHOD, "IC-NO3", "Nitrate by ion chromatography", "IC", now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (METHOD_ANALYTE, METHOD, ANALYTE, "mg/L", "0.5", "0.5", 48, 2500, now),
    )
    database.execute(
        """
        INSERT INTO qc_materials (id, code, lot, level, method_id, expiry_on, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (QC_MATERIAL, "QC-NORM", "L-77", "normal", METHOD, "2026-12-31", now),
    )
    database.execute(
        """
        INSERT INTO control_limits (
            id, qc_material_id, method_analyte_id, mean_value, sd_value, effective_from, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (CONTROL_LIMIT, QC_MATERIAL, METHOD_ANALYTE, "10.0", "1.0", "2026-01-01", now),
    )


def _sample(database: Database) -> str:
    sample = SampleRepository(database).register(
        actor="nour",
        client_id=CLIENT,
        code="NW-0001",
        matrix="groundwater",
        collected_at=COLLECTED,
    )
    return sample.id


def _second_analyte(database: Database) -> str:
    """A second analyte on its own method, so one sample can carry two tests."""
    now = format_instant(START)
    analyte = new_id("ana", clock=FixedClock(START), random_source=lambda n: b"\x0b" * n)
    method = new_id("mth", clock=FixedClock(START), random_source=lambda n: b"\x0d" * n)
    method_analyte = new_id("mta", clock=FixedClock(START), random_source=lambda n: b"\x0c" * n)
    database.execute(
        "INSERT INTO analytes (id, code, name, default_unit, created_at)"
        " VALUES (?, 'NO2', 'Nitrite', 'mg/L', ?)",
        (analyte, now),
    )
    database.execute(
        "INSERT INTO methods (id, code, name, technique, created_at)"
        " VALUES (?, 'IC-NO2', 'Nitrite by ion chromatography', 'IC', ?)",
        (method, now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.2', '0.2', 48, 1800, ?)
        """,
        (method_analyte, method, analyte, now),
    )
    return method_analyte


def _received_sample(database: Database) -> str:
    """A sample the counter has accepted, which is when the bench can touch it."""
    sample_id = _sample(database)
    SampleRepository(database).receive(
        actor="nour",
        sample_id=sample_id,
        received_at="2026-03-14T07:00:00Z",
        temperature_c="4.5",
        sealed=True,
        volume_ml=1000,
        hold_hours=48,
    )
    return sample_id


# -- the sample's own status follows the work on it ---------------------


def _released_result(database: Database, *, value: str = "7.4") -> tuple[str, str, str]:
    """Drive one test all the way to a released result and return its ids."""
    repo = TestRepository(database)
    runs = RunRepository(database)
    results = ResultRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_received_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    result = results.enter_result(actor="hala", test_id=test.id, value=value)
    results.verify_result(actor="nour", result_id=result.id)
    runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="10.1",
    )
    runs.complete_run(actor="nour", run_id=run.id)
    results.release_result(actor="nour", result_id=result.id)
    return test.sample_id, test.id, result.id
