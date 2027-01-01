"""The lifecycle of an analytical run.

A run moves through a small state machine: it is created, tests are attached,
it starts, controls are recorded beside the samples, and it completes only when
the quality control beside it passed. The gates live here rather than in the
command layer, so no caller can complete a run whose control failed or start one
with nothing on it.

These functions take the repository that owns the database and the audit log:
the run tables and the sample-test rows have to move together, and the audit
entry has to name the analyst who moved them.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Protocol

from specima.domain.qc import ControlPoint, Verdict, evaluate_history
from specima.domain.quantity import parse_decimal, plain
from specima.domain.state import advance
from specima.errors import NotFoundError, RuleViolation, StateError
from specima.ids import new_id
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.calibration import require_calibrated
from specima.store.limits_in_force import LIMITS_OF_RESULT
from specima.store.run_verdict import run_verdict
from specima.store.samples import SampleRepository
from specima.store.validation import require_text

__all__ = ["Bench", "abort_run", "complete_run", "record_control", "run_verdict", "start_run"]

if TYPE_CHECKING:  # the records live beside the repository that returns them
    from specima.store.runs import Run
from specima.store.testing import OrderedTest


class Bench(Protocol):
    """What the run lifecycle needs from the repository that calls it."""

    database: Database
    audit: AuditLog

    def get_run(self, run_id: str) -> Run: ...

    def get_test(self, test_id: str) -> OrderedTest: ...


def start_run(repository: Bench, *, actor: str, run_id: str) -> Run:
    """Start a planned run, re-checking the instrument it was planned on.

    The calibration gate is applied when the run is planned, and an instrument can leave service
    between planning and starting: it goes into maintenance, or it is retired. Starting is the
    moment the work actually happens, so the same gate is applied here again rather than trusting
    the state the run was created in.
    """
    run = repository.get_run(run_id)
    if run.instrument_id is not None:
        require_calibrated(
            repository.database, run.instrument_id, on=repository.database.now_text()
        )
    attached = repository.database.scalar(
        "SELECT count(*) FROM run_tests WHERE run_id = ?", (run_id,)
    )
    if not attached:
        raise RuleViolation("a run needs at least one test before it starts", run_id=run_id)
    new_status = advance("run", run.status, "start")
    now = repository.database.now_text()
    repository.database.execute(
        "UPDATE runs SET status = ?, started_at = ?, updated_at = ? WHERE id = ?",
        (new_status, now, now, run_id),
    )
    for row in repository.database.query_all(
        "SELECT sample_test_id FROM run_tests WHERE run_id = ?", (run_id,)
    ):
        test = repository.get_test(row["sample_test_id"])
        repository.database.execute(
            "UPDATE sample_tests SET status = ? WHERE id = ?",
            (advance("sample_test", test.status, "start"), test.id),
        )
    started_samples: dict[str, str] = {}
    for row in repository.database.query_all(
        "SELECT sample_test_id FROM run_tests WHERE run_id = ?", (run_id,)
    ):
        test = repository.get_test(row["sample_test_id"])
        started_samples[test.sample_id] = test.sample_id
    for sample_id in started_samples:
        SampleRepository(repository.database).mark_test_started(actor=actor, sample_id=sample_id)
    repository.audit.record(
        actor=actor,
        action="run.start",
        entity_type="run",
        entity_id=run_id,
        after={"status": new_status},
    )
    return repository.get_run(run_id)


# -- controls -----------------------------------------------------------


def _require_control_of_run(
    repository: Bench, run: Run, qc_material_id: str, method_analyte_id: str
) -> None:
    """Refuse a control material or analyte that belongs to another method than the run's.

    The limits are looked up by material and analyte, so without this check a control from one
    method can judge a run of another and the verdict is recorded as if it gated that run. The
    material names its method and the method-analyte names its own, and both have to be the run's.
    """
    material = repository.database.query_one(
        "SELECT method_id FROM qc_materials WHERE id = ?", (qc_material_id,)
    )
    if material is None:
        raise NotFoundError("no such control material", qc_material_id=qc_material_id)
    if str(material["method_id"]) != run.method_id:
        raise RuleViolation(
            "a control material from another method cannot judge this run",
            run=run.code,
            qc_material_id=qc_material_id,
        )
    analyte = repository.database.query_one(
        "SELECT method_id FROM method_analytes WHERE id = ?", (method_analyte_id,)
    )
    if analyte is None:
        raise NotFoundError("no such method analyte", method_analyte_id=method_analyte_id)
    if str(analyte["method_id"]) != run.method_id:
        raise RuleViolation(
            "a control analyte from another method cannot judge this run",
            run=run.code,
            method_analyte_id=method_analyte_id,
        )


def record_control(
    repository: Bench,
    *,
    actor: str,
    run_id: str,
    qc_material_id: str,
    method_analyte_id: str,
    value: str,
) -> dict[str, Any]:
    run = repository.get_run(run_id)
    if run.status not in {"running"}:
        raise StateError("controls are recorded on a running run", state=run.status)
    _require_control_of_run(repository, run, qc_material_id, method_analyte_id)
    today = repository.database.now_text()[:10]
    limits = repository.database.query_one(
        """
        SELECT mean_value, sd_value FROM control_limits
        WHERE qc_material_id = ? AND method_analyte_id = ?
          AND substr(effective_from, 1, 10) <= ?
        ORDER BY effective_from DESC, created_at DESC LIMIT 1
        """,
        (qc_material_id, method_analyte_id, today),
    )
    if limits is None:
        raise NotFoundError(
            "no control limits are in force for this material today; "
            "set them with `specima catalog limits-set --from DAY`",
            on=today,
            qc_material_id=qc_material_id,
            method_analyte_id=method_analyte_id,
        )
    point = ControlPoint(
        parse_decimal(value), Decimal(limits["mean_value"]), Decimal(limits["sd_value"])
    )
    history = [
        ControlPoint(
            Decimal(row["value"]),
            Decimal(row["mean_value"]),
            Decimal(row["sd_value"]),
        )
        for row in repository.database.query_all(
            f"""
            SELECT q.value AS value, c.mean_value AS mean_value, c.sd_value AS sd_value
            FROM qc_results q
            JOIN control_limits c ON c.id = {LIMITS_OF_RESULT}
            WHERE q.qc_material_id = ? AND q.method_analyte_id = ?
            ORDER BY q.entered_at, q.id
            """,
            (qc_material_id, method_analyte_id),
        )
    ]
    judgement = evaluate_history([*history, point])
    repository.database.execute(
        """
        INSERT INTO qc_results (
            id, run_id, qc_material_id, method_analyte_id, value,
            entered_at, entered_by, verdict, rule
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            new_id("qcr", clock=repository.database.clock),
            run_id,
            qc_material_id,
            method_analyte_id,
            plain(point.value),
            repository.database.now_text(),
            require_text(actor, "actor"),
            judgement.verdict.value,
            judgement.rule,
        ),
    )
    repository.audit.record(
        actor=actor,
        action="run.control",
        entity_type="run",
        entity_id=run_id,
        after={"verdict": judgement.verdict.value, "rule": judgement.rule, "z": plain(point.z)},
    )
    return judgement.as_dict()


def complete_run(repository: Bench, *, actor: str, run_id: str) -> Run:
    run = repository.get_run(run_id)
    controls = repository.database.scalar(
        "SELECT count(*) FROM qc_results WHERE run_id = ?", (run_id,)
    )
    if int(str(controls or 0)) == 0:
        raise RuleViolation(
            "a run cannot be completed before its control results are recorded",
            run_id=run_id,
        )
    verdict = run_verdict(repository, run_id)
    if verdict is Verdict.FAIL:
        raise RuleViolation(
            "the run's quality control failed, so the run cannot be completed",
            run_id=run_id,
        )
    new_status = advance("run", run.status, "complete")
    now = repository.database.now_text()
    repository.database.execute(
        "UPDATE runs SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
        (new_status, now, now, run_id),
    )
    for row in repository.database.query_all(
        "SELECT sample_test_id FROM run_tests WHERE run_id = ?", (run_id,)
    ):
        test = repository.get_test(row["sample_test_id"])
        if test.status == "running":
            repository.database.execute(
                "UPDATE sample_tests SET status = ? WHERE id = ?",
                (advance("sample_test", test.status, "result"), test.id),
            )
    repository.audit.record(
        actor=actor,
        action="run.complete",
        entity_type="run",
        entity_id=run_id,
        after={"status": new_status},
    )
    return repository.get_run(run_id)


def abort_run(repository: Bench, *, actor: str, run_id: str, reason: str) -> Run:
    """Abandon a run that will not produce a result.

    The run and its controls stay in the database: an abandoned batch is part of
    the instrument's history, and the reason is what an auditor asks for when the
    same instrument fails the same way twice. Tests still on the run move to
    cancelled so they leave the worklist.
    """
    run = repository.get_run(run_id)
    new_status = advance("run", run.status, "abort")
    clean_reason = require_text(reason, "reason")
    now = repository.database.now_text()
    repository.database.execute(
        "UPDATE runs SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
        (new_status, now, now, run_id),
    )
    for row in repository.database.query_all(
        "SELECT sample_test_id FROM run_tests WHERE run_id = ?", (run_id,)
    ):
        test = repository.get_test(row["sample_test_id"])
        if test.status in {"ordered", "scheduled", "running"}:
            action = "abandon" if test.status == "running" else "cancel"
            repository.database.execute(
                "UPDATE sample_tests SET status = ? WHERE id = ?",
                (advance("sample_test", test.status, action), test.id),
            )
    repository.audit.record(
        actor=actor,
        action="run.abort",
        entity_type="run",
        entity_id=run_id,
        before={"status": run.status},
        after={"status": new_status, "reason": clean_reason},
    )
    return repository.get_run(run_id)
