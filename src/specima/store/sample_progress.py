"""How a sample's own status follows the work on it.

A sample is not a document someone signs once; it moves because the bench moves. It
is received, the first test on it starts, every test on it has a value, and then two
things are decided by a person: that the values are verified, and that the sample is
released. The first two moves are the system's - they happen inside the transaction
that caused them - and the last two are commands, because a signature is not a
calculation.

The machine stays the only authority on what is legal. This module asks it, and
refuses with the reason a person needs: a release is refused while a test is still
running or its value is waiting to be verified, and archiving says what the sample
would have to reach first.

`store/samples.py` re-exports these names, so a caller keeps asking the aggregate.
"""

from __future__ import annotations

from typing import Protocol

from specima.domain.state import advance
from specima.errors import RuleViolation
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.sample_records import Sample
from specima.store.validation import require_text

OPEN = frozenset({"ordered", "scheduled", "running"})
AWAITING_VERIFICATION = frozenset({"resulted"})
TERMINAL = frozenset({"released", "cancelled"})


class SampleBook(Protocol):
    """What a sample move needs from the repository that owns the sample."""

    database: Database
    audit: AuditLog

    def get(self, sample_id: str) -> Sample: ...


def _test_statuses(book: SampleBook, sample_id: str) -> list[str]:
    rows = book.database.query_all(
        "SELECT status FROM sample_tests WHERE sample_id = ?", (sample_id,)
    )
    return [str(row["status"]) for row in rows]


def _move(book: SampleBook, *, actor: str, sample: Sample, action: str, note: str) -> Sample:
    new_status = advance("sample", sample.status, action)
    book.database.execute(
        "UPDATE samples SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, book.database.now_text(), sample.id),
    )
    book.audit.record(
        actor=actor,
        action=f"sample.{action}",
        entity_type="sample",
        entity_id=sample.id,
        before={"status": sample.status},
        after={"status": new_status, "note": note},
    )
    return book.get(sample.id)


def test_started(book: SampleBook, *, actor: str, sample_id: str) -> Sample:
    """The first test on the sample started: it is in testing now.

    Called inside the transaction that starts the run, so a sample is never left
    `received` with work under way on it.
    """
    sample = book.get(sample_id)
    if sample.status == "resulted":
        return _move(
            book,
            actor=actor,
            sample=sample,
            action="reopen",
            note="a new test started on a sample that had finished",
        )
    if sample.status != "received":
        return sample
    return _move(
        book, actor=actor, sample=sample, action="start_testing", note="a test on it started"
    )


def tests_finished(book: SampleBook, *, actor: str, sample_id: str) -> Sample:
    """Every test on the sample has a value: the sample is resulted.

    "Has a value" means the test is no longer open - resulted, verified or released.
    A sample whose tests were all cancelled is not resulted: nothing was measured, and
    saying it was would put a certificate on an empty sample.
    """
    sample = book.get(sample_id)
    if sample.status != "in_testing":
        return sample
    statuses = _test_statuses(book, sample_id)
    if not statuses or any(status in OPEN for status in statuses):
        return sample
    if all(status == "cancelled" for status in statuses):
        return sample
    return _move(
        book, actor=actor, sample=sample, action="finish_testing", note="every test has a value"
    )


def test_requeued(book: SampleBook, *, actor: str, sample_id: str) -> Sample:
    """A test went back to the worklist, so the sample is in testing again."""
    sample = book.get(sample_id)
    if sample.status != "resulted":
        return sample
    return _move(
        book, actor=actor, sample=sample, action="reopen", note="a test went back to the worklist"
    )


def verify(book: SampleBook, *, actor: str, sample_id: str, by: str) -> Sample:
    """A person checked the values: the sample is verified."""
    sample = book.get(sample_id)
    statuses = _test_statuses(book, sample_id)
    if any(status in OPEN for status in statuses):
        raise RuleViolation(
            "a sample with a test still open cannot be verified",
            code=sample.code,
            open_tests=sum(1 for status in statuses if status in OPEN),
        )
    if sample.status != "resulted":
        raise RuleViolation(
            "only a resulted sample can be verified",
            code=sample.code,
            status=sample.status,
        )
    signer = require_text(by, "who verified it")
    moved = _move(book, actor=actor, sample=sample, action="verify", note=f"verified by {signer}")
    book.audit.record(
        actor=actor,
        action="sample.verified_by",
        entity_type="sample",
        entity_id=sample.id,
        after={"by": signer},
    )
    return moved


def release(book: SampleBook, *, actor: str, sample_id: str, by: str) -> Sample:
    """A person released the sample: its report may go to the client.

    Refused while a test is open or a value is still waiting to be verified, because a
    release that covers an unfinished test is a promise the laboratory cannot keep.
    """
    sample = book.get(sample_id)
    statuses = _test_statuses(book, sample_id)
    if any(status in OPEN for status in statuses):
        raise RuleViolation(
            "a sample with a test still open cannot be released",
            code=sample.code,
            open_tests=sum(1 for status in statuses if status in OPEN),
        )
    awaiting = sum(1 for status in statuses if status in AWAITING_VERIFICATION)
    if awaiting:
        raise RuleViolation(
            "a sample with a value waiting to be verified cannot be released",
            code=sample.code,
            awaiting_verification=awaiting,
        )
    if sample.status != "verified":
        raise RuleViolation(
            "only a verified sample can be released",
            code=sample.code,
            status=sample.status,
        )
    signer = require_text(by, "who released it")
    moved = _move(book, actor=actor, sample=sample, action="release", note=f"released by {signer}")
    book.audit.record(
        actor=actor,
        action="sample.released_by",
        entity_type="sample",
        entity_id=sample.id,
        after={"by": signer},
    )
    return moved
