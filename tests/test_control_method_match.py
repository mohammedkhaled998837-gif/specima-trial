"""A run is judged only by a control from its own method.

The control result is what makes a run's numbers evidence, and the control limits belong to one
method-analyte of one method. The store looked up the limits by material and analyte without asking
whether either belonged to the run's method, so a control from another method could pass judgement
on this run and the verdict would be recorded as if it gated it.
"""

from __future__ import annotations

import pytest

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL, START, _received_sample
from specima.clock import format_instant
from specima.errors import RuleViolation
from specima.store.db import Database
from specima.store.runs import RunRepository
from specima.store.testing import TestRepository

OTHER_METHOD = "mth-om"
OTHER_MATERIAL = "qcm-om"
OTHER_ANALYTE = "mta-om"


def _other_method_control(database: Database) -> None:
    """A second method with its own analyte, control material and limits."""
    now = format_instant(START)
    database.execute(
        "INSERT INTO analytes (id, code, name, default_unit, created_at)"
        " VALUES ('ana-om', 'NO2', 'Nitrite', 'mg/L', ?)",
        (now,),
    )
    database.execute(
        "INSERT INTO methods (id, code, name, technique, created_at)"
        " VALUES (?, 'IC-NO2', 'Nitrite by ion chromatography', 'IC', ?)",
        (OTHER_METHOD, now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (id, method_id, analyte_id, unit, detection_limit,
                                     reporting_limit, hold_hours, price_cents, created_at)
        VALUES (?, ?, 'ana-om', 'mg/L', '0.2', '0.2', 48, 1800, ?)
        """,
        (OTHER_ANALYTE, OTHER_METHOD, now),
    )
    database.execute(
        """
        INSERT INTO qc_materials (id, code, lot, level, method_id, expiry_on, created_at)
        VALUES (?, 'QC-NO2', 'L-90', 'normal', ?, '2026-12-31', ?)
        """,
        (OTHER_MATERIAL, OTHER_METHOD, now),
    )
    database.execute(
        """
        INSERT INTO control_limits (id, qc_material_id, method_analyte_id, mean_value, sd_value,
                                    effective_from, created_at)
        VALUES ('ctl-om', ?, ?, '5.0', '0.5', '2026-01-01', ?)
        """,
        (OTHER_MATERIAL, OTHER_ANALYTE, now),
    )


def _running_run(database: Database) -> str:
    """A run of the seeded method with one test on it, already started."""
    tests = TestRepository(database)
    runs = RunRepository(database)
    test = tests.order_test(
        actor="nour", sample_id=_received_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    return run.id


def test_a_control_from_another_method_is_refused(database: Database) -> None:
    _other_method_control(database)
    run_id = _running_run(database)
    with pytest.raises(RuleViolation) as caught:
        RunRepository(database).record_control(
            actor="hala",
            run_id=run_id,
            qc_material_id=OTHER_MATERIAL,
            method_analyte_id=OTHER_ANALYTE,
            value="5.1",
        )
    assert "cannot judge this run" in str(caught.value)


def test_the_runs_own_control_still_records(database: Database) -> None:
    _other_method_control(database)
    run_id = _running_run(database)
    judgement = RunRepository(database).record_control(
        actor="hala",
        run_id=run_id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="10.1",
    )
    assert judgement["verdict"] == "pass"
