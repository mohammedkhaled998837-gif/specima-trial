"""A run only carries tests of its own method.

A run is one pass of one method's samples through an instrument: the controls beside it belong to
that method and the results that come out are that method's. Nothing in the store tied a test to the
run's method, so a test of another method could be scheduled on the run and be reported under a
control that never gated it.
"""

from __future__ import annotations

import pytest

from lab_setup import METHOD, METHOD_ANALYTE, START, _received_sample
from specima.clock import format_instant
from specima.errors import RuleViolation
from specima.store.db import Database
from specima.store.runs import RunRepository
from specima.store.testing import TestRepository

OTHER_METHOD = "mth-om"


def _other_method(database: Database) -> None:
    """A second method with one analyte, so a sample can carry a test of each."""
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
        VALUES ('mta-om', ?, 'ana-om', 'mg/L', '0.2', '0.2', 48, 1800, ?)
        """,
        (OTHER_METHOD, now),
    )


def _ordered_test(database: Database) -> str:
    test = TestRepository(database).order_test(
        actor="nour", sample_id=_received_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    return test.id


def test_a_test_of_another_method_is_refused(database: Database) -> None:
    _other_method(database)
    test_id = _ordered_test(database)
    runs = RunRepository(database)
    run = runs.create_run(actor="nour", method_id=OTHER_METHOD, analyst="hala")
    with pytest.raises(RuleViolation) as caught:
        runs.attach_test(actor="nour", run_id=run.id, test_id=test_id, position=1)
    assert "own method" in str(caught.value)


def test_a_test_of_the_runs_method_still_attaches(database: Database) -> None:
    _other_method(database)
    test_id = _ordered_test(database)
    runs = RunRepository(database)
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test_id, position=1)
    assert runs.get_test(test_id).status == "scheduled"
