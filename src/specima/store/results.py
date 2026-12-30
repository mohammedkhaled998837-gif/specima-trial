"""Results: the value that comes off the bench and goes to the client.

A result is entered against an ordered test, verified by a second pair of eyes,
and released only once its run is completed with passing controls. The gates are
in the state machine and in :meth:`ResultRepository.release_result`; a released
result is never edited, only amended.
"""

from specima.domain.quantity import plain
from specima.domain.state import advance
from specima.errors import NotFoundError, RuleViolation, StateError, require_found
from specima.ids import new_id, validate_id
from specima.store.base import Database, Repository
from specima.store.counters import bump
from specima.store.result_records import Result, read_measurement, result_from_row
from specima.store.samples import SampleRepository
from specima.store.testing import TestRepository
from specima.store.validation import require_text

__all__ = ["Result", "ResultRepository"]


class ResultRepository(Repository):
    """Reads and writes results and enforces the release gates."""

    def __init__(self, database: Database) -> None:
        super().__init__(database)
        self.tests = TestRepository(database)

    def enter_result(
        self,
        *,
        actor: str,
        test_id: str,
        value: str,
        qualifier: str = "none",
        comment: str | None = None,
    ) -> Result:
        test = self.tests.get_test(test_id)
        if test.status not in {"running", "resulted"}:
            raise StateError(
                "results are entered for a running or resulted test", state=test.status
            )
        analyte = self.database.query_one(
            """
                SELECT ma.unit AS unit, ma.detection_limit AS detection_limit
                FROM method_analytes ma WHERE ma.id = ?
                """,
            (test.method_analyte_id,),
        )
        if analyte is None:
            raise NotFoundError("no such method analyte", method_analyte_id=test.method_analyte_id)
        measurement = read_measurement(
            value,
            qualifier,
            unit_text=str(analyte["unit"]),
            detection_limit=str(analyte["detection_limit"]),
        )
        result_id = new_id("res", clock=self.database.clock)
        existing = self.database.query_one(
            "SELECT id FROM results WHERE sample_test_id = ?", (test_id,)
        )
        if existing is not None:
            raise StateError("this test already has a result", test_id=test_id)
        self.database.execute(
            """
                INSERT INTO results (
                    id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                    entered_by, status, comment
                ) VALUES (?, ?, ?, ?, 1, ?, ?, 'draft', ?)
                """,
            (
                result_id,
                test_id,
                plain(measurement.value),
                measurement.qualifier.value,
                self.database.now_text(),
                require_text(actor, "actor"),
                comment,
            ),
        )
        self.audit.record(
            actor=actor,
            action="result.enter",
            entity_type="result",
            entity_id=result_id,
            after={"test_id": test_id, "text": str(measurement)},
        )
        SampleRepository(self.database).mark_tests_finished(actor=actor, sample_id=test.sample_id)
        return self.get_result(result_id)

    def get_result(self, result_id: str) -> Result:
        validate_id("res", result_id)
        row = require_found(
            self.database.query_one("SELECT * FROM results WHERE id = ?", (result_id,)),
            "no such result",
            result_id=result_id,
        )
        return result_from_row(row)

    def amend_result(
        self,
        *,
        actor: str,
        result_id: str,
        value: str,
        qualifier: str = "none",
        comment: str | None = None,
    ) -> Result:
        """Replace a released value with a corrected one, keeping the trail."""
        before = self.get_result(result_id)
        new_status = advance("result", before.status, "amend")
        test = self.tests.get_test(before.sample_test_id)
        analyte = self.database.query_one(
            "SELECT ma.unit AS unit, ma.detection_limit AS detection_limit "
            "FROM method_analytes ma WHERE ma.id = ?",
            (test.method_analyte_id,),
        )
        if analyte is None:
            raise NotFoundError("no such method analyte", method_analyte_id=test.method_analyte_id)
        measurement = read_measurement(
            value,
            qualifier,
            unit_text=str(analyte["unit"]),
            detection_limit=str(analyte["detection_limit"]),
        )
        self.database.execute(
            """
            UPDATE results
            SET value = ?, qualifier = ?, status = ?, verified_at = NULL, verified_by = NULL,
                comment = ?
            WHERE id = ?
            """,
            (plain(measurement.value), measurement.qualifier.value, new_status, comment, result_id),
        )
        self.audit.record(
            actor=actor,
            action="result.amend",
            entity_type="result",
            entity_id=result_id,
            before={"value": before.value, "qualifier": before.qualifier},
            after={"value": plain(measurement.value), "qualifier": measurement.qualifier.value},
        )
        return self.get_result(result_id)

    def verify_result(self, *, actor: str, result_id: str) -> Result:
        result = self.get_result(result_id)
        action = "reverify" if result.status == "amended" else "verify"
        new_status = advance("result", result.status, action)
        verifier = require_text(actor, "actor")
        if verifier.casefold() == self._value_author(result).strip().casefold():
            raise RuleViolation("a different person must verify the result", result_id=result_id)
        self.database.execute(
            "UPDATE results SET status = ?, verified_at = ?, verified_by = ? WHERE id = ?",
            (
                new_status,
                self.database.now_text(),
                verifier,
                result_id,
            ),
        )
        self.audit.record(
            actor=actor, action="result.verify", entity_type="result", entity_id=result_id
        )
        return self.get_result(result_id)

    def _value_author(self, result: Result) -> str:
        """Who wrote the value being verified: the last correction, or the first entry."""
        row = self.database.query_one(
            "SELECT actor FROM audit_entries WHERE entity_type = 'result' AND entity_id = ? "
            "AND action = 'result.amend' ORDER BY rowid DESC LIMIT 1",
            (result.id,),
        )
        return result.entered_by if row is None else str(row["actor"])

    def release_result(self, *, actor: str, result_id: str) -> Result:
        result = self.get_result(result_id)
        run = self.database.query_one(
            """
                SELECT r.id AS id
                FROM runs r
                JOIN run_tests rt ON rt.run_id = r.id
                WHERE rt.sample_test_id = ? AND r.status = 'completed'
                """,
            (result.sample_test_id,),
        )
        if run is None:
            raise RuleViolation(
                "a result cannot be released before its run is completed",
                result_id=result_id,
            )
        # Everything that can refuse is decided before the first write: a release
        # that fails half-way would leave a released result on an unreleased test.
        new_status = advance("result", result.status, "release")
        test = self.tests.get_test(result.sample_test_id)
        test_target: str | None = None
        if test.status != "released":
            prepared = (
                advance("sample_test", test.status, "verify")
                if test.status == "resulted"
                else test.status
            )
            test_target = advance("sample_test", prepared, "release")
        bump(self.database, "results_released")
        self.database.execute("UPDATE results SET status = ? WHERE id = ?", (new_status, result_id))
        if test_target is not None:
            self.database.execute(
                "UPDATE sample_tests SET status = ? WHERE id = ?", (test_target, test.id)
            )
        self.audit.record(
            actor=actor, action="result.release", entity_type="result", entity_id=result_id
        )
        SampleRepository(self.database).mark_tests_finished(actor=actor, sample_id=test.sample_id)
        return self.get_result(result_id)
