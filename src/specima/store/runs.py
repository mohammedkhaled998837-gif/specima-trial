"""Analytical runs: an instrument, the tests on it, and the controls beside them.

A run is the unit a laboratory judges: its controls say whether the numbers beside
them can be trusted, so a run that fails its controls cannot be completed and its
results cannot be released. The lifecycle gates themselves live in
:mod:`specima.store.runcontrol`; this module is the repository that holds a run and
the tests attached to it.
"""

from typing import Any

from specima.domain.qc import Verdict
from specima.domain.state import advance
from specima.errors import RuleViolation, StateError, require_found
from specima.ids import new_id, validate_id
from specima.records import Record, record
from specima.store import runcontrol
from specima.store.base import Repository
from specima.store.calibration import require_calibrated
from specima.store.testing import OrderedTest, TestRepository
from specima.store.validation import require_text


@record
class Run(Record):
    """One pass of samples and controls through an instrument."""

    id: str
    code: str
    method_id: str
    instrument_id: str | None
    analyst: str
    status: str
    started_at: str | None
    completed_at: str | None


class RunRepository(Repository):
    """Reads and writes runs and the tests attached to them.

    A run needs the tests on it, so this repository reads them through the test
    repository rather than duplicating the row mapping.
    """

    def get_test(self, test_id: str) -> OrderedTest:
        """The ordered test a run carries."""
        return TestRepository(self.database).get_test(test_id)

    def list_runs(self, *, status: str | None = None) -> list[Run]:
        """Runs by state, newest first."""
        if status is None:
            rows = self.database.query_all(
                "SELECT * FROM runs ORDER BY created_at DESC, rowid DESC"
            )
        else:
            rows = self.database.query_all(
                "SELECT * FROM runs WHERE status = ? ORDER BY created_at DESC, rowid DESC",
                (status,),
            )
        return [_run_from_row(row) for row in rows]

    def create_run(
        self,
        *,
        actor: str,
        method_id: str,
        analyst: str,
        instrument_id: str | None = None,
    ) -> Run:
        clean_analyst = require_text(analyst, "analyst")
        method = require_found(
            self.database.query_one(
                "SELECT id, instrument_id FROM methods WHERE id = ?", (method_id,)
            ),
            "no such method",
            method_id=method_id,
        )
        resolved_instrument = (
            instrument_id if instrument_id is not None else method["instrument_id"]
        )
        if resolved_instrument is not None:
            require_calibrated(self.database, resolved_instrument, on=self.database.now_text())
        run_id = new_id("run", clock=self.database.clock)
        code = f"R-{run_id[-6:]}"
        self.database.execute(
            """
            INSERT INTO runs (
                id, code, method_id, instrument_id, analyst, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'planned', ?, ?)
            """,
            (
                run_id,
                code,
                method["id"],
                resolved_instrument,
                clean_analyst,
                self.database.now_text(),
                self.database.now_text(),
            ),
        )
        run = self.get_run(run_id)
        self.audit.record(
            actor=actor,
            action="run.create",
            entity_type="run",
            entity_id=run_id,
            after=run.as_dict(),
        )
        return run

    def get_run(self, run_id: str) -> Run:
        validate_id("run", run_id)
        row = require_found(
            self.database.query_one("SELECT * FROM runs WHERE id = ?", (run_id,)),
            "no such run",
            run_id=run_id,
        )
        return _run_from_row(row)

    def attach_test(
        self, *, actor: str, run_id: str, test_id: str, position: int, dilution_factor: int = 1
    ) -> None:
        run = self.get_run(run_id)
        test = self.get_test(test_id)
        if run.status != "planned":
            raise StateError("tests can only be added to a planned run", state=run.status)
        if test.status != "ordered":
            raise StateError("only an ordered test can be scheduled", state=test.status)
        if self._method_of_test(test.id) != run.method_id:
            raise RuleViolation(
                "a test can only be attached to a run of its own method",
                run=run.code,
                test_id=test.id,
            )
        if isinstance(dilution_factor, bool) or not isinstance(dilution_factor, int):
            raise RuleViolation(
                "dilution factor must be a whole number", value=repr(dilution_factor)
            )
        if dilution_factor < 1:
            raise RuleViolation("dilution factor must be one or more", value=dilution_factor)
        self.database.execute(
            """
            INSERT INTO run_tests (run_id, sample_test_id, position, dilution_factor)
            VALUES (?, ?, ?, ?)
            """,
            (run_id, test_id, position, dilution_factor),
        )
        new_status = advance("sample_test", test.status, "schedule")
        self.database.execute(
            "UPDATE sample_tests SET status = ? WHERE id = ?", (new_status, test_id)
        )
        self.audit.record(
            actor=actor,
            action="run.attach",
            entity_type="run",
            entity_id=run_id,
            after={"test_id": test_id, "position": position},
        )

    def _method_of_test(self, test_id: str) -> str:
        """The method an ordered test belongs to, through its method-analyte."""
        row = require_found(
            self.database.query_one(
                """
                SELECT ma.method_id AS method_id
                FROM sample_tests t
                JOIN method_analytes ma ON ma.id = t.method_analyte_id
                WHERE t.id = ?
                """,
                (test_id,),
            ),
            "no such test",
            test_id=test_id,
        )
        return str(row["method_id"])

    def start_run(self, *, actor: str, run_id: str) -> Run:
        """Start a planned run that has at least one test on it."""
        return runcontrol.start_run(self, actor=actor, run_id=run_id)

    def record_control(
        self,
        *,
        actor: str,
        run_id: str,
        qc_material_id: str,
        method_analyte_id: str,
        value: str,
    ) -> dict[str, Any]:
        """Record a control result and judge it against the control limits."""
        return runcontrol.record_control(
            self,
            actor=actor,
            run_id=run_id,
            qc_material_id=qc_material_id,
            method_analyte_id=method_analyte_id,
            value=value,
        )

    def run_verdict(self, run_id: str) -> Verdict:
        """The verdict the run's controls add up to."""
        return runcontrol.run_verdict(self, run_id)

    def complete_run(self, *, actor: str, run_id: str) -> Run:
        """Complete a run whose controls passed."""
        return runcontrol.complete_run(self, actor=actor, run_id=run_id)

    def abort_run(self, *, actor: str, run_id: str, reason: str) -> Run:
        """Abandon a run that will not produce a result, cancelling its tests."""
        return runcontrol.abort_run(self, actor=actor, run_id=run_id, reason=reason)


def _run_from_row(row: Any) -> Run:
    return Run(
        id=row["id"],
        code=row["code"],
        method_id=row["method_id"],
        instrument_id=row["instrument_id"],
        analyst=row["analyst"],
        status=row["status"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
    )
