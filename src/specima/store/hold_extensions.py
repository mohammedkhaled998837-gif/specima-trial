"""Hold-time extensions: asking for more time, and who grants it.

A method carries a hold time measured from collection, and a test that is run
after it is not evidence. When the bench cannot make that window, the answer is
not to quietly run it late: the analyst records a request, someone with the
authority approves or refuses it, and only an approval moves the test's due date.

The trail matters more than the arithmetic: an auditor asks who granted the
extension, when, and why, and the record answers all three.
"""

from typing import Any

from specima.clock import add_hours, format_instant, parse_instant
from specima.errors import InputError, RuleViolation, require_found
from specima.ids import new_id
from specima.records import Record, record
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.testing import TestRepository
from specima.store.validation import require_text

MAX_EXTENSION_HOURS = 24 * 30
DECIDABLE = frozenset({"requested"})
UNEXTENDABLE_TEST_STATES = frozenset({"released", "cancelled"})


@record
class HoldExtension(Record):
    """One request for more time on one ordered test."""

    id: str
    sample_test_id: str
    requested_hours: int
    reason: str
    requested_at: str
    requested_by: str
    status: str
    decided_at: str | None
    decided_by: str | None
    decision_note: str | None


def request_extension(
    database: Database, *, actor: str, test_id: str, hours: int, reason: str
) -> HoldExtension:
    """Record a request for more time on a test that has not been released."""
    if isinstance(hours, bool) or not isinstance(hours, int):
        raise InputError("hours must be a whole number", hours=repr(hours))
    if hours < 1 or hours > MAX_EXTENSION_HOURS:
        raise InputError(
            "an extension asks for between 1 and 720 hours",
            hours=hours,
            maximum=MAX_EXTENSION_HOURS,
        )
    test = TestRepository(database).get_test(test_id)
    if test.status in UNEXTENDABLE_TEST_STATES:
        raise RuleViolation(
            "this test cannot be extended in its current state",
            test_id=test_id,
            status=test.status,
        )
    open_request = database.query_one(
        "SELECT id FROM hold_extensions WHERE sample_test_id = ? AND status = 'requested'",
        (test_id,),
    )
    if open_request is not None:
        raise RuleViolation("this test already has an open extension request", test_id=test_id)
    extension_id = new_id("hex", clock=database.clock)
    clean_reason = require_text(reason, "reason")
    database.execute(
        """
        INSERT INTO hold_extensions (
            id, sample_test_id, requested_hours, reason, requested_at,
            requested_by, status
        ) VALUES (?, ?, ?, ?, ?, ?, 'requested')
        """,
        (
            extension_id,
            test_id,
            hours,
            clean_reason,
            database.now_text(),
            require_text(actor, "actor"),
        ),
    )
    extension = get_extension(database, extension_id)
    AuditLog(database).record(
        actor=actor,
        action="test.extend_request",
        entity_type="sample_test",
        entity_id=test_id,
        after=extension.as_dict(),
    )
    return extension


def decide_extension(
    database: Database,
    *,
    actor: str,
    extension_id: str,
    approve: bool,
    note: str | None = None,
) -> HoldExtension:
    """Grant or refuse an open request; only a grant moves the test's due date."""
    extension = get_extension(database, extension_id)
    if extension.status not in DECIDABLE:
        raise RuleViolation(
            "this request has already been decided",
            extension_id=extension_id,
            status=extension.status,
        )
    test = TestRepository(database).get_test(extension.sample_test_id)
    if test.status in UNEXTENDABLE_TEST_STATES:
        raise RuleViolation(
            "the test cannot be extended in its current state",
            test_id=test.id,
            status=test.status,
        )
    status = "approved" if approve else "refused"
    now = database.now_text()
    database.execute(
        """
        UPDATE hold_extensions
        SET status = ?, decided_at = ?, decided_by = ?, decision_note = ?
        WHERE id = ?
        """,
        (status, now, require_text(actor, "actor"), note, extension_id),
    )
    if approve:
        moved = add_hours(parse_instant(test.due_at), extension.requested_hours)
        database.execute(
            "UPDATE sample_tests SET due_at = ? WHERE id = ?",
            (format_instant(moved), test.id),
        )
    decided = get_extension(database, extension_id)
    AuditLog(database).record(
        actor=actor,
        action=f"test.extend_{status}",
        entity_type="sample_test",
        entity_id=test.id,
        before={"due_at": test.due_at},
        after={"due_at": moved_text(database, test.id), "note": note},
    )
    return decided


def moved_text(database: Database, test_id: str) -> str:
    """The test's due date as it now stands."""
    return TestRepository(database).get_test(test_id).due_at


def get_extension(database: Database, extension_id: str) -> HoldExtension:
    """One extension request by its identifier."""
    row = require_found(
        database.query_one("SELECT * FROM hold_extensions WHERE id = ?", (extension_id,)),
        "no such extension request",
        extension_id=extension_id,
    )
    return _from_row(row)


def extensions_for(database: Database, test_id: str) -> list[HoldExtension]:
    """Every extension request on one test, oldest first."""
    rows = database.query_all(
        "SELECT * FROM hold_extensions WHERE sample_test_id = ? ORDER BY requested_at, rowid",
        (test_id,),
    )
    return [_from_row(row) for row in rows]


def _from_row(row: Any) -> HoldExtension:
    return HoldExtension(
        id=row["id"],
        sample_test_id=row["sample_test_id"],
        requested_hours=int(row["requested_hours"]),
        reason=row["reason"],
        requested_at=row["requested_at"],
        requested_by=row["requested_by"],
        status=row["status"],
        decided_at=row["decided_at"],
        decided_by=row["decided_by"],
        decision_note=row["decision_note"],
    )
