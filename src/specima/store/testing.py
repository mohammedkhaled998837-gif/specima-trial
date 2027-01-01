"""Ordered tests, analytical runs, quality control and results.

This is the bench. A client orders tests on a sample; the analyst schedules them
onto a run of an instrument; the run carries control results beside the samples;
a failing control stops the run from being completed; a completed run lets its
results be verified; a verified result can be released. Each of those gates is a
state machine move or a rule in this module, not a convention.

Due dates come from the method's hold time: a nitrate that must be analysed
within 48 hours of collection is due 48 hours after it was collected, so the
worklist shows what is about to expire rather than what someone hopes to finish.
"""

from datetime import timedelta
from typing import Any

from specima.clock import add_hours, format_instant, parse_date, parse_instant
from specima.domain.state import advance
from specima.errors import NotFoundError, RuleViolation, StateError, require_found
from specima.ids import new_id, validate_id
from specima.records import Record, record
from specima.store.aliquots import aliquot_by_label
from specima.store.base import Repository
from specima.store.clients import require_client_allows
from specima.store.prices import price_for
from specima.store.samples import SampleRepository
from specima.store.validation import require_text


@record
class OrderedTest(Record):
    """One analyte ordered on one sample."""

    id: str
    sample_id: str
    method_analyte_id: str
    status: str
    ordered_at: str
    due_at: str
    price_cents: int
    rush: bool


class TestRepository(Repository):
    """Reads and writes ordered tests on a sample."""

    # -- ordered tests ------------------------------------------------------

    def order_test(
        self,
        *,
        actor: str,
        sample_id: str,
        method_analyte_id: str,
        rush: bool = False,
        aliquot_label: str | None = None,
        quote_id: str | None = None,
        price_cents: int | None = None,
    ) -> OrderedTest:
        sample = require_found(
            self.database.query_one("SELECT * FROM samples WHERE id = ?", (sample_id,)),
            "no such sample",
            sample_id=sample_id,
        )
        require_client_allows(self.database, client_id=str(sample["client_id"]), purpose="work")
        if sample["status"] in {"rejected", "disposed"}:
            raise StateError(
                "a rejected or disposed sample cannot be tested", state=sample["status"]
            )
        analyte = self.database.query_one(
            "SELECT * FROM method_analytes WHERE id = ?", (method_analyte_id,)
        )
        if analyte is None:
            raise NotFoundError("no such method analyte", method_analyte_id=method_analyte_id)
        existing = self.database.query_one(
            "SELECT id FROM sample_tests WHERE sample_id = ? AND method_analyte_id = ?",
            (sample_id, method_analyte_id),
        )
        if existing is not None:
            raise StateError("this test is already ordered on the sample", sample_id=sample_id)
        aliquot_id = None
        if aliquot_label is not None:
            aliquot = aliquot_by_label(self.database, sample["code"], aliquot_label)
            if aliquot.sample_id != sample_id:
                raise StateError("that aliquot belongs to another sample", label=aliquot_label)
            aliquot_id = aliquot.id
        test_id = new_id("tst", clock=self.database.clock)
        ordered_at = self.database.clock.now()
        collected = parse_instant(sample["collected_at"])
        due_at = add_hours(collected, int(analyte["hold_hours"]))
        price = price_for(
            self.database,
            client_id=str(sample["client_id"]),
            method_analyte_id=method_analyte_id,
            on_date=collected.date(),
            rush=rush,
        )
        agreed = price.price_cents if price_cents is None else price_cents
        self.database.execute(
            """
            INSERT INTO sample_tests (
                id, sample_id, method_analyte_id, status, ordered_at, due_at,
                price_cents, rush, aliquot_id, quote_id, agreed_rush_bp
            ) VALUES (?, ?, ?, 'ordered', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                test_id,
                sample_id,
                method_analyte_id,
                format_instant(ordered_at),
                format_instant(due_at),
                agreed,
                1 if rush else 0,
                aliquot_id,
                quote_id,
                price.rush_surcharge_bp,
            ),
        )
        test = self.get_test(test_id)
        self.audit.record(
            actor=actor,
            action="test.order",
            entity_type="sample_test",
            entity_id=test_id,
            after=test.as_dict(),
        )
        return test

    def cancel_test(self, *, actor: str, test_id: str, reason: str) -> OrderedTest:
        """Cancel an ordered test that will not be run.

        A test that already has a result is not cancelled: the value exists, and
        the record has to keep it. A cancelled test stops appearing on the
        worklist and is not billed.
        """
        test = self.get_test(test_id)
        existing = self.database.query_one(
            "SELECT id FROM results WHERE sample_test_id = ?", (test_id,)
        )
        if existing is not None:
            raise RuleViolation("this test already has a result", test_id=test_id)
        new_status = advance("sample_test", test.status, "cancel")
        clean_reason = require_text(reason, "reason")
        self.database.execute(
            "UPDATE sample_tests SET status = ? WHERE id = ?", (new_status, test_id)
        )
        self.audit.record(
            actor=actor,
            action="test.cancel",
            entity_type="sample_test",
            entity_id=test_id,
            before={"status": test.status},
            after={"status": new_status, "reason": clean_reason},
        )
        return self.get_test(test_id)

    def requeue_test(self, *, actor: str, test_id: str, reason: str) -> OrderedTest:
        """Put a test back on the worklist when the run it was on stopped.

        A test in flight has left the worklist for a run. When that run stops without
        the test being run - an instrument failed, the analyst went home, the run was
        started by mistake - the client's test is still owed, and `cancel` is refused
        while work is under way. This is the move that returns it to `scheduled`: the
        row leaves the run it was on, its due date is untouched, and the sample it
        belongs to goes back to `in_testing` if it had already finished.
        """
        test = self.get_test(test_id)
        existing = self.database.query_one(
            "SELECT id FROM results WHERE sample_test_id = ?", (test_id,)
        )
        if existing is not None:
            raise RuleViolation("this test already has a result", test_id=test_id)
        new_status = advance("sample_test", test.status, "requeue")
        clean_reason = require_text(reason, "reason")
        self.database.execute(
            "UPDATE sample_tests SET status = ? WHERE id = ?", (new_status, test_id)
        )
        self.database.execute("DELETE FROM run_tests WHERE sample_test_id = ?", (test_id,))
        self.audit.record(
            actor=actor,
            action="test.requeue",
            entity_type="sample_test",
            entity_id=test_id,
            before={"status": test.status},
            after={"status": new_status, "reason": clean_reason},
        )
        SampleRepository(self.database).mark_test_requeued(actor=actor, sample_id=test.sample_id)
        return self.get_test(test_id)

    def test_for_analyte(self, sample_id: str, analyte_code: str) -> OrderedTest | None:
        """The ordered test for one analyte on one sample, if it was ordered."""
        row = self.database.query_one(
            """
            SELECT st.id AS id
            FROM sample_tests st
            JOIN method_analytes ma ON ma.id = st.method_analyte_id
            JOIN analytes a ON a.id = ma.analyte_id
            WHERE st.sample_id = ? AND a.code = ?
            ORDER BY st.ordered_at DESC
            LIMIT 1
            """,
            (sample_id, analyte_code.strip().upper()),
        )
        return None if row is None else self.get_test(row["id"])

    def get_test(self, test_id: str) -> OrderedTest:
        validate_id("tst", test_id)
        row = require_found(
            self.database.query_one("SELECT * FROM sample_tests WHERE id = ?", (test_id,)),
            "no such ordered test",
            test_id=test_id,
        )
        return _test_from_row(row)

    def list_tests(
        self,
        *,
        sample_id: str | None = None,
        status: str | None = None,
        due_before: str | None = None,
    ) -> list[OrderedTest]:
        """Ordered tests, narrowed by any combination of sample, status and due date.

        `due_before` takes an ISO date and means "due on or before that day", which is
        how a bench asks what it owes by the end of the week: the due instant carries a
        time, so the comparison is against the whole day rather than its midnight.
        """
        clauses: list[str] = []
        params: list[object] = []
        if sample_id is not None:
            clauses.append("sample_id = ?")
            params.append(sample_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if due_before is not None:
            clauses.append("due_at < ?")
            params.append((parse_date(due_before) + timedelta(days=1)).isoformat())
        where = "" if not clauses else " WHERE " + " AND ".join(clauses)
        rows = self.database.query_all(
            f"SELECT * FROM sample_tests{where} ORDER BY due_at, id",  # nosec B608
            params,
        )
        return [_test_from_row(row) for row in rows]

    # -- runs ---------------------------------------------------------------

    # -- run lifecycle ------------------------------------------------------


def _test_from_row(row: Any) -> OrderedTest:
    return OrderedTest(
        id=row["id"],
        sample_id=row["sample_id"],
        method_analyte_id=row["method_analyte_id"],
        status=row["status"],
        ordered_at=row["ordered_at"],
        due_at=row["due_at"],
        price_cents=int(row["price_cents"]),
        rush=bool(row["rush"]),
    )
