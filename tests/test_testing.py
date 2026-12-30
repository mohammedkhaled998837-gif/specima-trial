"""Ordered tests, runs, controls and results against a real database."""

from __future__ import annotations

import pytest

from lab_setup import (
    COLLECTED,
    METHOD,
    METHOD_ANALYTE,
    QC_MATERIAL,
    START,
    _received_sample,
    _released_result,
    _sample,
    _second_analyte,
)
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, NotFoundError, RuleViolation, StateError
from specima.ids import new_id
from specima.store.certificate import sample_certificate
from specima.store.compliance import evaluate_sample
from specima.store.db import Database
from specima.store.result_queue import pending_results
from specima.store.results import ResultRepository
from specima.store.runs import RunRepository
from specima.store.samples import SampleRepository
from specima.store.testing import OrderedTest, TestRepository


def _method_of(database: Database, test_id: str) -> str:
    """The method an ordered test belongs to, which the run it goes on has to match."""
    row = database.query_one(
        """
        SELECT ma.method_id AS method_id
        FROM sample_tests t
        JOIN method_analytes ma ON ma.id = t.method_analyte_id
        WHERE t.id = ?
        """,
        (test_id,),
    )
    assert row is not None
    return str(row["method_id"])


def test_order_test_uses_the_hold_time_for_the_due_date(database: Database) -> None:
    repo = TestRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_received_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    assert test.status == "ordered"
    assert test.due_at == "2026-03-16T07:00:00Z"
    assert test.price_cents == 2500
    assert test.rush is False


def test_ordering_the_same_test_twice_is_refused(database: Database) -> None:
    repo = TestRepository(database)
    sample_id = _sample(database)
    repo.order_test(actor="nour", sample_id=sample_id, method_analyte_id=METHOD_ANALYTE)
    with pytest.raises(StateError):
        repo.order_test(actor="nour", sample_id=sample_id, method_analyte_id=METHOD_ANALYTE)


def test_ordering_unknown_references_is_not_found(database: Database) -> None:
    repo = TestRepository(database)
    with pytest.raises(NotFoundError):
        repo.order_test(actor="nour", sample_id="smp_" + "0" * 26, method_analyte_id=METHOD_ANALYTE)
    with pytest.raises(NotFoundError):
        repo.order_test(
            actor="nour", sample_id=_sample(database), method_analyte_id="mta_" + "0" * 26
        )


def test_a_rejected_sample_cannot_be_tested(database: Database) -> None:
    sample_id = _sample(database)
    database.execute("UPDATE samples SET status = 'rejected' WHERE id = ?", (sample_id,))
    with pytest.raises(StateError):
        TestRepository(database).order_test(
            actor="nour", sample_id=sample_id, method_analyte_id=METHOD_ANALYTE
        )


def test_a_run_must_have_a_test_before_it_starts(database: Database) -> None:
    runs = RunRepository(database)
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    with pytest.raises(RuleViolation):
        runs.start_run(actor="nour", run_id=run.id)


def test_attach_start_and_complete_a_run(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_received_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    assert repo.get_test(test.id).status == "scheduled"
    started = runs.start_run(actor="nour", run_id=run.id)
    assert started.status == "running"
    assert repo.get_test(test.id).status == "running"
    with pytest.raises(RuleViolation, match="control results"):
        runs.complete_run(actor="nour", run_id=run.id)
    runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="10.2",
    )
    completed = runs.complete_run(actor="nour", run_id=run.id)
    assert completed.status == "completed"
    assert repo.get_test(test.id).status == "resulted"


def test_a_failing_control_blocks_the_run(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    verdict = runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="13.5",
    )
    assert verdict["verdict"] == "fail"
    assert verdict["rule"] == "1-3s"
    with pytest.raises(RuleViolation):
        runs.complete_run(actor="nour", run_id=run.id)


def test_a_passing_control_lets_the_run_complete(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    verdict = runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="10.2",
    )
    assert verdict["verdict"] == "pass"
    assert runs.complete_run(actor="nour", run_id=run.id).status == "completed"


def test_controls_need_defined_limits(database: Database) -> None:
    runs = RunRepository(database)
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    database.execute("UPDATE runs SET status = 'running' WHERE id = ?", (run.id,))
    with pytest.raises(NotFoundError):
        runs.record_control(
            actor="hala",
            run_id=run.id,
            qc_material_id=QC_MATERIAL,
            method_analyte_id="mta_" + "0" * 26,
            value="10",
        )


def test_results_are_entered_verified_and_released_in_order(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    results = ResultRepository(database)
    runs = RunRepository(database)
    result = results.enter_result(actor="hala", test_id=test.id, value="7.4")
    assert result.status == "draft"
    with pytest.raises(RuleViolation):
        results.release_result(actor="nour", result_id=result.id)
    verified = results.verify_result(actor="nour", result_id=result.id)
    assert verified.status == "verified"
    runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="10.1",
    )
    runs.complete_run(actor="nour", run_id=run.id)
    released = results.release_result(actor="nour", result_id=result.id)
    assert released.status == "released"
    assert repo.get_test(test.id).status == "released"


def test_a_non_detect_result_is_qualified(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    result = ResultRepository(database).enter_result(
        actor="hala", test_id=test.id, value="0.5", qualifier="non_detect"
    )
    assert result.qualifier == "non_detect"
    assert result.value == "0.5"


def test_a_second_result_on_one_test_is_refused(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    results = ResultRepository(database)
    runs = RunRepository(database)
    results.enter_result(actor="hala", test_id=test.id, value="7.4")
    with pytest.raises(StateError):
        results.enter_result(actor="hala", test_id=test.id, value="7.5")


def test_a_released_result_can_be_amended_and_verified_again(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    results = ResultRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    result = results.enter_result(actor="hala", test_id=test.id, value="7.4")
    results.verify_result(actor="nour", result_id=result.id)
    runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="10.1",
    )
    runs.complete_run(actor="nour", run_id=run.id)
    released = results.release_result(actor="nour", result_id=result.id)
    assert released.status == "released"

    amended = results.amend_result(
        actor="nour", result_id=result.id, value="7.6", comment="transcription slip"
    )
    assert amended.status == "amended"
    assert amended.value == "7.6"
    assert amended.verified_by is None
    assert results.verify_result(actor="nour", result_id=result.id).status == "verified"


def test_an_ordered_test_can_be_cancelled(database: Database) -> None:
    repository = TestRepository(database)
    ordered = _ordered_test(database)
    cancelled = repository.cancel_test(actor="nour", test_id=ordered.id, reason="client withdrew")
    assert cancelled.status == "cancelled"
    entries = database.query_all(
        "SELECT after_json FROM audit_entries WHERE action = 'test.cancel'"
    )
    assert entries
    assert "client withdrew" in str(entries[0]["after_json"])


def test_a_test_with_a_result_is_not_cancelled(database: Database) -> None:
    repository = TestRepository(database)
    ordered = _ordered_test(database)
    database.execute(
        """
        INSERT INTO results (
            id, sample_test_id, value, qualifier, dilution_factor, entered_at,
            entered_by, status
        ) VALUES (?, ?, '7.4', 'none', 1, '2026-03-14T08:00:00Z', 'hala', 'draft')
        """,
        (new_id("res", clock=FixedClock(START)), ordered.id),
    )
    with pytest.raises(RuleViolation):
        repository.cancel_test(actor="nour", test_id=ordered.id, reason="too late")


def _ordered_test(database: Database) -> OrderedTest:
    """One ordered test on a freshly registered sample, with the due date from the method."""
    samples = SampleRepository(database)
    client = database.query_one("SELECT id FROM clients WHERE code = 'NW-1'")
    assert client is not None
    sample = samples.register(
        actor="nour",
        client_id=client["id"],
        code=f"NW-{new_id('smp', clock=FixedClock(START))[-6:]}",
        matrix="groundwater",
        collected_at=COLLECTED,
    )
    return TestRepository(database).order_test(
        actor="nour", sample_id=sample.id, method_analyte_id=METHOD_ANALYTE
    )


def test_runs_are_listed_newest_first(database: Database) -> None:
    repository = RunRepository(database)
    first = repository.create_run(actor="nour", method_id=METHOD, analyst="hala")
    second = repository.create_run(actor="nour", method_id=METHOD, analyst="omar")
    listed = repository.list_runs()
    assert [run.id for run in listed][:2] == [second.id, first.id]
    assert [run.analyst for run in listed][:2] == ["omar", "hala"]


def test_runs_can_be_narrowed_to_one_state(database: Database) -> None:
    repository = RunRepository(database)
    repository.create_run(actor="nour", method_id=METHOD, analyst="hala")
    assert repository.list_runs(status="planned")
    assert repository.list_runs(status="completed") == []


def test_a_re_released_amended_result_keeps_the_test_released(database: Database) -> None:
    """Releasing the correction must not fail on the test's terminal state.

    The test is already `released`: the amendment goes out under that release, so
    the second release changes the result and leaves the test where it is. It also
    must not fail after writing the result: a release that raises once the row has
    moved is a half-applied change with no audit entry.
    """
    repo = TestRepository(database)
    runs = RunRepository(database)
    results = ResultRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    result = results.enter_result(actor="hala", test_id=test.id, value="7.4")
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
    results.amend_result(
        actor="nour", result_id=result.id, value="7.6", comment="transcription slip"
    )
    results.verify_result(actor="nour", result_id=result.id)

    again = results.release_result(actor="nour", result_id=result.id)

    assert again.status == "released"
    assert again.value == "7.6"
    assert repo.get_test(test.id).status == "released"
    releases = database.query_all(
        "SELECT count(*) AS count FROM audit_entries WHERE action = 'result.release'"
    )
    assert int(releases[0]["count"]) == 2, "each release is audited, including the second"


def test_a_value_below_the_detection_limit_keeps_its_meaning(database: Database) -> None:
    """`<0.5` is not 0.5: it says the instrument could not see that low."""
    repo = TestRepository(database)
    runs = RunRepository(database)
    results = ResultRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)

    entered = results.enter_result(actor="hala", test_id=test.id, value="<0.5")

    assert entered.qualifier == "non_detect"
    assert entered.value == "0.5"
    assert "non_detect" in str(entered)


def test_a_greater_than_value_is_refused_rather_than_stripped(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    results = ResultRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    with pytest.raises(InputError, match="greater-than"):
        results.enter_result(actor="hala", test_id=test.id, value=">0.5")


def test_a_run_with_no_controls_cannot_be_completed(database: Database) -> None:
    """The documented rule: a run is judged by its controls, so it needs some."""
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    with pytest.raises(RuleViolation, match="control results"):
        runs.complete_run(actor="nour", run_id=run.id)
    assert runs.get_run(run.id).status == "running", "the refusal changed nothing"


def test_two_controls_four_sd_apart_stop_the_run(database: Database) -> None:
    """R-4s is a rule about the run, not about one control's history.

    Each control sits 2.1 SD from its own mean, which is a warning, not a
    rejection. Together they are 4.2 SD apart inside one run, which is the rule
    that only a run-level judgement can apply.
    """
    repo = TestRepository(database)
    runs = RunRepository(database)
    second_material = new_id("qcm", clock=FixedClock(START), random_source=lambda n: b"\x09" * n)
    second_limit = new_id("ctl", clock=FixedClock(START), random_source=lambda n: b"\x0a" * n)
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO qc_materials (id, code, lot, level, method_id, expiry_on, created_at)
        VALUES (?, 'QC-LOW', 'L-78', 'low', ?, '2026-12-31', ?)
        """,
        (second_material, METHOD, now),
    )
    database.execute(
        """
        INSERT INTO control_limits (
            id, qc_material_id, method_analyte_id, mean_value, sd_value, effective_from, created_at
        ) VALUES (?, ?, ?, '10.0', '1.0', '2026-01-01', ?)
        """,
        (second_limit, second_material, METHOD_ANALYTE, now),
    )
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    high = runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="12.1",
    )
    low = runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=second_material,
        method_analyte_id=METHOD_ANALYTE,
        value="7.9",
    )
    assert high["verdict"] == "warn"
    assert low["verdict"] == "warn"

    assert runs.run_verdict(run.id) == "fail"
    with pytest.raises(RuleViolation, match="quality control failed"):
        runs.complete_run(actor="nour", run_id=run.id)


def test_the_certificate_carries_only_released_results(database: Database) -> None:
    """A verified value is not yet a result the laboratory stands behind."""
    repo = TestRepository(database)
    sample_id, _, _ = _released_result(database)
    second = repo.order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=_second_analyte(database)
    )
    database.execute(
        "INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor,"
        " entered_at, entered_by, status) VALUES (?, ?, '8.1', 'none', 1, ?, 'hala', 'verified')",
        (new_id("res", clock=FixedClock(START)), second.id, format_instant(START)),
    )

    certificate = sample_certificate(database, sample_code="NW-0001")

    assert len(certificate["results"]) == 1
    assert certificate["results"][0]["analyte"] == "NO3"
    assert certificate["results"][0]["value"] == "7.4"
    assert certificate["results"][0]["verdict"] == "not_assessed"


def test_an_amended_result_leaves_the_certificate_until_it_is_released_again(
    database: Database,
) -> None:
    """A withdrawn value must not sit on a certificate beside its replacement."""
    results = ResultRepository(database)
    sample_id, _test_id, result_id = _released_result(database)
    assert len(sample_certificate(database, sample_code="NW-0001")["results"]) == 1

    results.amend_result(actor="nour", result_id=result_id, value="7.6", comment="slip")
    assert sample_certificate(database, sample_code="NW-0001")["results"] == []
    assert evaluate_sample(database, sample_id) == []

    results.verify_result(actor="nour", result_id=result_id)
    assert sample_certificate(database, sample_code="NW-0001")["results"] == []

    results.release_result(actor="nour", result_id=result_id)
    again = sample_certificate(database, sample_code="NW-0001")["results"]
    assert len(again) == 1
    assert again[0]["value"] == "7.6"


def test_a_cancelled_test_is_not_on_the_certificate(database: Database) -> None:
    repo = TestRepository(database)
    sample_id, _, _ = _released_result(database)
    ordered = repo.order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=_second_analyte(database)
    )
    repo.cancel_test(actor="nour", test_id=ordered.id, reason="client withdrew")
    certificate = sample_certificate(database, sample_code="NW-0001")
    assert len(certificate["results"]) == 1


def test_a_certificate_for_an_unknown_sample_is_refused(database: Database) -> None:
    with pytest.raises(NotFoundError, match="no such sample"):
        sample_certificate(database, sample_code="NW-9999")


def test_the_pending_list_says_what_is_holding_a_result_up(database: Database) -> None:
    """A draft on a run that has not completed is blocked; a verified one waits."""
    repo = TestRepository(database)
    runs = RunRepository(database)
    results = ResultRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    result = results.enter_result(actor="hala", test_id=test.id, value="7.4")

    waiting = pending_results(database)
    assert len(waiting) == 1
    assert waiting[0]["status"] == "draft"
    assert waiting[0]["run"] == "running"
    assert waiting[0]["blocked_by"] == "the run is not complete"

    results.verify_result(actor="nour", result_id=result.id)
    runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="10.1",
    )
    runs.complete_run(actor="nour", run_id=run.id)

    after = pending_results(database, stage="verified")
    assert len(after) == 1
    assert after[0]["blocked_by"] == "awaiting the next step"

    results.release_result(actor="nour", result_id=result.id)
    assert pending_results(database) == []


def test_an_amended_result_is_back_on_the_pending_list(database: Database) -> None:
    """A withdrawn value is work to do, not a finished one."""
    results = ResultRepository(database)
    _, _, result_id = _released_result(database)
    assert pending_results(database) == []
    results.amend_result(actor="nour", result_id=result_id, value="7.6", comment="slip")
    waiting = pending_results(database)
    assert len(waiting) == 1
    assert waiting[0]["status"] == "amended"


def test_an_unknown_result_stage_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="unknown result stage"):
        pending_results(database, stage="archived")


def test_aborting_a_run_cancels_the_tests_on_it(database: Database) -> None:
    """An abandoned batch leaves the worklist, and keeps its reason.

    `abort_run` was the one run-control path with no test: a run that will not
    produce a result has to stop the tests that were scheduled on it, or they sit
    on the bench for ever.
    """
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)

    aborted = runs.abort_run(actor="nour", run_id=run.id, reason="instrument lost vacuum")

    assert aborted.status == "aborted"
    assert repo.get_test(test.id).status == "cancelled"
    entry = database.query_one("SELECT after_json FROM audit_entries WHERE action = 'run.abort'")
    assert entry is not None
    assert "instrument lost vacuum" in str(entry["after_json"])


def test_a_completed_run_is_not_aborted(database: Database) -> None:
    runs = RunRepository(database)
    repo = TestRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    runs.record_control(
        actor="hala",
        run_id=run.id,
        qc_material_id=QC_MATERIAL,
        method_analyte_id=METHOD_ANALYTE,
        value="10.2",
    )
    runs.complete_run(actor="nour", run_id=run.id)
    with pytest.raises(StateError):
        runs.abort_run(actor="nour", run_id=run.id, reason="too late")


def test_aborting_needs_a_reason(database: Database) -> None:
    runs = RunRepository(database)
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    with pytest.raises(InputError):
        runs.abort_run(actor="nour", run_id=run.id, reason="   ")


# -- the sample's own status follows the work on it ---------------------


def test_a_sample_is_in_testing_once_a_test_on_it_starts(database: Database) -> None:
    repo = TestRepository(database)
    samples = SampleRepository(database)
    runs = RunRepository(database)
    sample_id = _received_sample(database)
    test = repo.order_test(actor="nour", sample_id=sample_id, method_analyte_id=METHOD_ANALYTE)
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    assert samples.get(sample_id).status == "received"
    runs.start_run(actor="nour", run_id=run.id)
    assert samples.get(sample_id).status == "in_testing"


def test_a_sample_is_resulted_once_every_test_on_it_has_a_value(database: Database) -> None:
    sample_id, _test_id, _result_id = _released_result(database)
    samples = SampleRepository(database)
    assert samples.get(sample_id).status == "resulted"


def test_a_sample_is_verified_and_released_by_a_person(database: Database) -> None:
    sample_id, _, _ = _released_result(database)
    samples = SampleRepository(database)
    verified = samples.verify_sample(actor="nour", sample_id=sample_id, by="dr hala")
    assert verified.status == "verified"
    released = samples.release_sample(actor="nour", sample_id=sample_id, by="dr hala")
    assert released.status == "released"


def test_a_sample_cannot_be_verified_while_a_test_on_it_is_open(database: Database) -> None:
    sample_id, _, _ = _released_result(database)
    repo = TestRepository(database)
    runs = RunRepository(database)
    second = repo.order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=_second_analyte(database)
    )
    run = runs.create_run(actor="nour", method_id=_method_of(database, second.id), analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=second.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    with pytest.raises(RuleViolation, match="still open"):
        SampleRepository(database).verify_sample(actor="nour", sample_id=sample_id, by="dr hala")


def test_a_sample_cannot_be_released_before_it_is_verified(database: Database) -> None:
    sample_id, _, _ = _released_result(database)
    with pytest.raises(RuleViolation, match="only a verified sample"):
        SampleRepository(database).release_sample(actor="nour", sample_id=sample_id, by="dr hala")


def test_a_released_sample_is_the_one_that_can_be_archived(database: Database) -> None:
    sample_id, _, _ = _released_result(database)
    samples = SampleRepository(database)
    with pytest.raises(StateError):
        samples.advance_status(actor="nour", sample_id=sample_id, action="archive")
    samples.verify_sample(actor="nour", sample_id=sample_id, by="dr hala")
    samples.release_sample(actor="nour", sample_id=sample_id, by="dr hala")
    assert samples.advance_status(actor="nour", sample_id=sample_id, action="archive").status == (
        "archived"
    )


def test_a_requeued_test_takes_its_sample_back_to_in_testing(database: Database) -> None:
    repo = TestRepository(database)
    samples = SampleRepository(database)
    runs = RunRepository(database)
    sample_id = _received_sample(database)
    test = repo.order_test(actor="nour", sample_id=sample_id, method_analyte_id=METHOD_ANALYTE)
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    assert samples.get(sample_id).status == "in_testing"
    requeued = repo.requeue_test(actor="nour", test_id=test.id, reason="instrument failed")
    assert requeued.status == "scheduled"
    assert requeued.id == test.id
    assert samples.get(sample_id).status == "in_testing"


def test_a_requeued_test_leaves_the_run_it_was_on(database: Database) -> None:
    repo = TestRepository(database)
    runs = RunRepository(database)
    test = repo.order_test(
        actor="nour", sample_id=_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    repo.requeue_test(actor="nour", test_id=test.id, reason="instrument failed")
    attached = database.query_all(
        "SELECT sample_test_id FROM run_tests WHERE sample_test_id = ?", (test.id,)
    )
    assert attached == []


def test_a_test_with_a_value_cannot_be_requeued(database: Database) -> None:
    _, test_id, _ = _released_result(database)
    with pytest.raises(RuleViolation, match="already has a result"):
        TestRepository(database).requeue_test(actor="nour", test_id=test_id, reason="oops")


def test_a_sample_cannot_be_received_before_it_was_collected(database: Database) -> None:
    """The courier leg is negative, which means one of the two timestamps is wrong.

    `receive` accepted a received_at earlier than the sample's collected_at, and the
    hold check then measured a negative leg and passed it. The two instants are facts
    about the same sample, so a pair that cannot be true is refused as input.
    """
    sample_id = _sample(database)
    with pytest.raises(InputError, match="before it was collected"):
        SampleRepository(database).receive(
            actor="nour",
            sample_id=sample_id,
            received_at="2026-03-14T06:00:00Z",
            temperature_c="4.5",
            sealed=True,
            volume_ml=1000,
            hold_hours=48,
        )


def test_a_sample_cannot_be_collected_in_the_future(database: Database) -> None:
    """A collection instant after now makes every later date in the record wrong.

    The hold window and the due date of every test are measured from the collection
    instant, so a sample registered as collected ten months from now would sit outside
    every worklist until then. It was accepted; it is refused as input now.
    """
    client = database.query_one("SELECT id FROM clients")
    assert client is not None
    with pytest.raises(InputError, match="in the future"):
        SampleRepository(database).register(
            actor="nour",
            client_id=str(client["id"]),
            code="NW-9999",
            matrix="soil",
            collected_at="2027-01-01T00:00:00Z",
        )


def test_a_sample_cannot_be_received_in_the_future(database: Database) -> None:
    """A receipt stamped after now makes the hold look expired and rejects good work.

    `receive` measured the courier leg from the collection instant to the receipt, so
    a receipt typed with next year's date turned a fresh sample into an expired one and
    the laboratory refused it. The timestamp is wrong, not the sample.
    """
    sample_id = _sample(database)
    with pytest.raises(InputError, match="received in the future"):
        SampleRepository(database).receive(
            actor="nour",
            sample_id=sample_id,
            received_at="2027-01-01T00:00:00Z",
            temperature_c="4.5",
            sealed=True,
            volume_ml=1000,
            hold_hours=48,
        )


def test_listing_tests_narrows_by_sample_and_status_together(database: Database) -> None:
    """Two filters at once are an AND, not a choice: the list must honour both.

    `list_tests` builds its WHERE clause from whichever filters it is given, so the
    combination is the case that can go wrong quietly - a sample filter alone would
    return a test in another state and the caller would believe the status held.
    """
    repo = TestRepository(database)
    sample_id = _received_sample(database)
    first = repo.order_test(actor="nour", sample_id=sample_id, method_analyte_id=METHOD_ANALYTE)
    second = repo.order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=_second_analyte(database)
    )
    repo.cancel_test(actor="nour", test_id=second.id, reason="client withdrew it")
    ordered = repo.list_tests(sample_id=sample_id, status="ordered")
    assert [test.id for test in ordered] == [first.id]
    cancelled = repo.list_tests(sample_id=sample_id, status="cancelled")
    assert [test.id for test in cancelled] == [second.id]
    assert len(repo.list_tests(sample_id=sample_id)) == 2


def test_the_worklist_can_be_asked_for_what_is_due_by_a_day(database: Database) -> None:
    """`due_before` is a day, not an instant: it includes work due during that day.

    A bench asks what it owes by Friday, and a test due at 07:00 on Friday is part of
    Friday's work. The filter therefore compares against the day after, and the tests
    due later are left out.
    """
    repo = TestRepository(database)
    sample_id = _received_sample(database)
    early = repo.order_test(actor="nour", sample_id=sample_id, method_analyte_id=METHOD_ANALYTE)
    later = repo.order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=_second_analyte(database)
    )
    assert repo.list_tests(due_before="2026-03-15") == []
    due = repo.list_tests(due_before="2026-03-16")
    assert {test.id for test in due} == {early.id, later.id}
    assert repo.list_tests(due_before="2026-12-31") != []


def test_listing_samples_narrows_by_client_and_status_together(database: Database) -> None:
    """The two filters are an AND, and a client with nothing in a state gets nothing."""
    other = new_id("clt", clock=FixedClock(START), random_source=lambda n: b"\x21" * n)
    database.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at)"
        " VALUES (?, 'NW-2', 'Other', ?, ?)",
        (other, format_instant(START), format_instant(START)),
    )
    mine = _received_sample(database)
    theirs = SampleRepository(database).register(
        actor="nour",
        client_id=other,
        code="NW-9001",
        matrix="soil",
        collected_at="2026-03-14T06:00:00Z",
    )
    samples = SampleRepository(database)
    row = database.query_one("SELECT id FROM clients ORDER BY code LIMIT 1")
    assert row is not None
    by_client = samples.list(client_id=str(row["id"]))
    assert mine in [sample.id for sample in by_client]
    assert theirs.id not in [sample.id for sample in by_client]
    assert [sample.id for sample in samples.list(client_id=other)] == [theirs.id]
    assert samples.list(client_id=other, status="released") == []
