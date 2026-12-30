"""A run cannot start on an instrument that has left service.

The calibration gate is applied when a run is planned, which is the moment the bench reserves the
instrument. Between planning and starting, an instrument can go into maintenance or be retired, and
the run would then start on it - the same refusal the planner met, skipped by the later path.
"""

from __future__ import annotations

import pytest

from lab_setup import METHOD, METHOD_ANALYTE, _received_sample
from specima.errors import RuleViolation
from specima.store.db import Database
from specima.store.instruments import add_instrument, record_maintenance
from specima.store.runs import RunRepository
from specima.store.testing import TestRepository


def _bound_instrument(database: Database) -> str:
    """An instrument, calibrated for the year, that the method is set up to run on."""
    instrument = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    database.execute(
        "UPDATE instruments SET calibrated_at = ?, calibration_due_on = ? WHERE id = ?",
        ("2026-01-02T09:00:00Z", "2026-12-31", instrument.id),
    )
    database.execute("UPDATE methods SET instrument_id = ? WHERE id = ?", (instrument.id, METHOD))
    return instrument.code


def _planned_run(database: Database) -> str:
    """A run of the seeded method with one ordered test on it, ready to start."""
    tests = TestRepository(database)
    runs = RunRepository(database)
    test = tests.order_test(
        actor="nour", sample_id=_received_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    return run.id


def test_planning_a_run_refuses_an_instrument_under_maintenance(database: Database) -> None:
    code = _bound_instrument(database)
    record_maintenance(database, actor="nour", code=code, reason="lamp replacement")
    with pytest.raises(RuleViolation) as caught:
        RunRepository(database).create_run(actor="nour", method_id=METHOD, analyst="hala")
    assert "not active" in str(caught.value)


def test_starting_a_run_refuses_the_same_instrument(database: Database) -> None:
    code = _bound_instrument(database)
    run_id = _planned_run(database)
    record_maintenance(database, actor="nour", code=code, reason="lamp replacement")
    with pytest.raises(RuleViolation) as caught:
        RunRepository(database).start_run(actor="nour", run_id=run_id)
    assert "not active" in str(caught.value)


def test_a_run_on_an_instrument_in_service_still_starts(database: Database) -> None:
    _bound_instrument(database)
    run_id = _planned_run(database)
    started = RunRepository(database).start_run(actor="nour", run_id=run_id)
    assert started.status == "running"
