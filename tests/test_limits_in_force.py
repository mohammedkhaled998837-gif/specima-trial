"""A control is judged by the limits in force on its own day, whatever was entered since.

The fixture's limits (mean 10, SD 1) run from January. Each case adds a second set and then
measures the same control, 10.5, which is half an SD away under the first set.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, QC_MATERIAL
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, NotFoundError, RuleViolation
from specima.store.control_materials import ControlMaterialRepository
from specima.store.db import Database
from specima.store.files import invoice_rows
from specima.store.method_readiness import method_readiness
from specima.store.qc_chart import qc_chart
from specima.store.runs import RunRepository
from specima.store.samples import SampleRepository
from specima.store.sites import add_permit_limit, add_site
from specima.store.testing import TestRepository


def _on(database: Database, day: str) -> None:
    database.clock = FixedClock(
        datetime.fromisoformat(f"{day}T09:00:00").replace(tzinfo=timezone.utc)
    )


def _limits(database: Database, *, mean: str, sd: str, start: str) -> None:
    ControlMaterialRepository(database).set_control_limits(
        actor="nour",
        material_code="QC-NORM",
        method_analyte_id=METHOD_ANALYTE,
        mean=mean,
        sd=sd,
        effective_from=start,
    )


def _control(database: Database, day: str, value: str = "10.5") -> tuple[str, str]:
    """Start a run on ``day``, measure the control once; return the run and the verdict."""
    _on(database, day)
    now = format_instant(database.clock.now())
    samples, runs = SampleRepository(database), RunRepository(database)
    sample = samples.register(
        actor="nour", client_id=CLIENT, code=f"S-{day}", matrix="groundwater", collected_at=now
    )
    samples.receive(
        actor="nour",
        sample_id=sample.id,
        received_at=now,
        temperature_c="4.5",
        sealed=True,
        volume_ml=500,
        hold_hours=48,
    )
    test = TestRepository(database).order_test(
        actor="nour", sample_id=sample.id, method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    judged = runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value=value,
    )
    return run.id, str(judged["verdict"])


def test_stricter_limits_entered_ahead_do_not_fail_a_good_control(database: Database) -> None:
    _limits(database, mean="13", sd="0.5", start="2026-05-01")
    run, verdict = _control(database, "2026-04-20")
    assert verdict == "pass"
    assert RunRepository(database).run_verdict(run) == "pass"


def test_wider_limits_entered_ahead_do_not_pass_a_bad_control(database: Database) -> None:
    _limits(database, mean="10", sd="5", start="2026-05-01")
    run, verdict = _control(database, "2026-04-20", value="14")
    assert verdict == "fail"
    with pytest.raises(RuleViolation, match="quality control failed"):
        RunRepository(database).complete_run(actor="nour", run_id=run)


def test_the_new_limits_judge_from_their_first_day(database: Database) -> None:
    _limits(database, mean="13", sd="0.5", start="2026-05-01")
    assert _control(database, "2026-04-30")[1] == "pass"
    assert _control(database, "2026-05-01")[1] == "fail"
    assert _control(database, "2026-05-02", value="13.1")[1] == "pass"


def test_an_earlier_run_keeps_the_limits_of_its_own_day(database: Database) -> None:
    run, _ = _control(database, "2026-04-20")
    _limits(database, mean="13", sd="0.5", start="2026-05-01")
    _on(database, "2026-05-10")
    assert RunRepository(database).run_verdict(run) == "pass"
    chart = qc_chart(database, since="2026-04-01", until="2026-04-30", material=None, analyte=None)
    assert [(row["mean"], row["verdict"]) for row in chart] == [("10.0", "pass")]


def test_a_second_set_of_limits_does_not_count_a_control_twice(database: Database) -> None:
    """Ten points on one side of the mean fail a run; six points are not ten."""
    _limits(database, mean="10", sd="1", start="2026-04-01")
    for day in range(1, 7):
        assert _control(database, f"2026-04-0{day}")[1] == "pass"


def test_a_control_before_the_first_limits_is_refused(database: Database) -> None:
    database.execute("UPDATE control_limits SET effective_from = '2026-05-01'")
    with pytest.raises(NotFoundError, match="limits-set"):
        _control(database, "2026-04-20")
    assert method_readiness(database)[0]["unguarded"] == 1
    _on(database, "2026-05-01")
    assert method_readiness(database)[0]["unguarded"] == 0


@pytest.mark.parametrize("day", ["20261130", "2026-W48-1"])
def test_an_undashed_day_is_refused_before_it_is_stored(database: Database, day: str) -> None:
    site = add_site(
        database, actor="nour", client_id=CLIENT, code="OUT-1", name="Outfall", matrix="wastewater"
    )
    with pytest.raises(InputError, match="YYYY-MM-DD"):
        _limits(database, mean="10", sd="1", start=day)
    with pytest.raises(InputError, match="YYYY-MM-DD"):
        ControlMaterialRepository(database).add_control_material(
            actor="nour", code="QC-2", lot="L2", level="low", method_code="IC-NO3", expiry_on=day
        )
    with pytest.raises(InputError, match="YYYY-MM-DD"):
        add_permit_limit(
            database,
            actor="nour",
            site_id=site,
            analyte_code="NO3",
            comparison="max",
            unit="mg/L",
            effective_from=day,
            upper="10",
        )
    with pytest.raises(InputError, match="YYYY-MM-DD"):
        invoice_rows(database, since=day)
