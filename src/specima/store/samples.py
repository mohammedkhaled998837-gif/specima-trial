"""Samples: registration, receipt and the chain of custody."""

from decimal import Decimal

from specima.clock import format_instant, parse_instant
from specima.domain.intake import Intake, IntakeDecision, IntakeRules, evaluate
from specima.domain.quantity import plain
from specima.domain.state import advance
from specima.errors import (
    DuplicateError,
    InputError,
    NotFoundError,
    RuleViolation,
    StateError,
    require_found,
)
from specima.ids import new_id, validate_id
from specima.store import sample_progress
from specima.store.base import Database, Repository
from specima.store.clients import ClientRepository
from specima.store.counters import bump
from specima.store.custody import CustodyRepository
from specima.store.lookup import filtered_rows, row_by_code
from specima.store.sample_records import MATRICES, Sample, sample_from_row
from specima.store.validation import clean_optional, require_identifier, require_not_after

__all__ = ["MATRICES", "Sample", "SampleRepository"]


class SampleRepository(Repository):
    """Reads and writes samples and their custody events."""

    def __init__(self, database: Database) -> None:
        super().__init__(database)
        self.clients = ClientRepository(database)

    def register(
        self,
        *,
        actor: str,
        client_id: str,
        code: str,
        matrix: str,
        collected_at: str,
        site_id: str | None = None,
        notes: str | None = None,
    ) -> Sample:
        self.clients.get(client_id)
        clean_code = require_identifier(code, "sample code", minimum=2, maximum=24)
        if matrix not in MATRICES:
            raise InputError("unknown matrix", matrix=matrix, known=list(MATRICES))
        collected = parse_instant(collected_at)
        # Every later date in the record - the hold window, the due date of each test,
        # the turnaround - is measured from the collection instant, so one that has not
        # happened yet would put the sample outside every worklist until it did.
        require_not_after(
            collected,
            parse_instant(self.database.now_text()),
            message="a sample cannot be collected in the future",
            field="collected_at",
            code=clean_code,
        )
        if self.by_code(clean_code) is not None:
            raise DuplicateError("a sample with this code already exists", code=clean_code)
        sample_id = new_id("smp", clock=self.database.clock)
        now = self.database.now_text()
        self.database.execute(
            """
            INSERT INTO samples (
                id, code, client_id, site_id, matrix, collected_at, status, sealed,
                notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'registered', 1, ?, ?, ?)
            """,
            (
                sample_id,
                clean_code,
                client_id,
                site_id,
                matrix,
                format_instant(collected),
                clean_optional(notes, "notes"),
                now,
                now,
            ),
        )
        bump(self.database, "samples_registered")
        sample = self.get(sample_id)
        self.audit.record(
            actor=actor,
            action="sample.register",
            entity_type="sample",
            entity_id=sample_id,
            after=sample.as_dict(),
        )
        return sample

    def receive(
        self,
        *,
        actor: str,
        sample_id: str,
        received_at: str,
        temperature_c: str,
        sealed: bool,
        volume_ml: int | None,
        hold_hours: int,
        rules: IntakeRules | None = None,
    ) -> IntakeDecision:
        """Record the counter's intake decision for a registered sample."""
        sample = self.get(sample_id)
        if sample.status != "registered":
            raise StateError(
                "only a registered sample can be received",
                sample_id=sample_id,
                state=sample.status,
            )
        temperature = Decimal(temperature_c)
        # A receipt stamped after now makes the courier leg longer than it was, and a
        # hold that has not run out reads as expired - so a typo in the date rejects a
        # sample that was fine. The timestamp is what is wrong.
        require_not_after(
            parse_instant(received_at),
            parse_instant(self.database.now_text()),
            message="a sample cannot be received in the future",
            field="received_at",
            code=sample.code,
        )
        intake = Intake(
            collected_at=parse_instant(sample.collected_at),
            received_at=parse_instant(received_at),
            hold_hours=hold_hours,
            sealed=sealed,
            temperature_c=temperature,
            volume_ml=volume_ml,
        )
        decision = evaluate(intake, rules or IntakeRules())
        new_status = advance("sample", sample.status, "receive" if decision.accepted else "reject")
        self._record_intake(
            sample_id=sample_id,
            status=new_status,
            intake=intake,
            temperature=temperature,
            sealed=sealed,
            reason=",".join(reason.value for reason in decision.reasons),
        )
        after = self.get(sample_id)
        self.audit.record(
            actor=actor,
            action="sample.receive" if decision.accepted else "sample.reject",
            entity_type="sample",
            entity_id=sample_id,
            before={"status": sample.status},
            after={"status": after.status, "reasons": [r.value for r in decision.reasons]},
        )
        CustodyRepository(self.database).add_custody(
            actor=actor,
            sample_id=sample_id,
            action="received",
            at=received_at,
            counterparty=sample.client_id,
            note=decision.summary,
        )
        return decision

    def mark_test_started(self, *, actor: str, sample_id: str) -> Sample:
        """The first test on the sample started; it is in testing now."""
        return sample_progress.test_started(self, actor=actor, sample_id=sample_id)

    def mark_tests_finished(self, *, actor: str, sample_id: str) -> Sample:
        """Every test on the sample has a value; the sample is resulted."""
        return sample_progress.tests_finished(self, actor=actor, sample_id=sample_id)

    def mark_test_requeued(self, *, actor: str, sample_id: str) -> Sample:
        """A test went back to the worklist; the sample is in testing again."""
        return sample_progress.test_requeued(self, actor=actor, sample_id=sample_id)

    def verify_sample(self, *, actor: str, sample_id: str, by: str) -> Sample:
        """A person checked the values on the sample."""
        return sample_progress.verify(self, actor=actor, sample_id=sample_id, by=by)

    def release_sample(self, *, actor: str, sample_id: str, by: str) -> Sample:
        """A person released the sample; its report may go to the client."""
        return sample_progress.release(self, actor=actor, sample_id=sample_id, by=by)

    def _record_intake(
        self,
        *,
        sample_id: str,
        status: str,
        intake: Intake,
        temperature: Decimal,
        sealed: bool,
        reason: str,
    ) -> None:
        """Write the counter's reading and its decision in one statement.

        Accepted and rejected samples carry the same facts - when it arrived, how
        cold, whether it was sealed - and differ only in the status and the reason,
        so one statement writes both and there is no second place to forget a
        column.
        """
        self.database.execute(
            """
            UPDATE samples
            SET status = ?, received_at = ?, temperature_c = ?, sealed = ?,
                rejection_reason = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                format_instant(intake.received_at),
                plain(temperature),
                1 if sealed else 0,
                reason or None,
                self.database.now_text(),
                sample_id,
            ),
        )

    def advance_status(self, *, actor: str, sample_id: str, action: str) -> Sample:
        """Move a sample along its declared machine (archive, dispose, ...).

        The two moves that carry rules of their own - verifying and releasing - are refused here:
        their rules need the signer and the state of the sample's tests, and this path has neither.
        They are reached through :meth:`verify_sample` and :meth:`release_sample`, which apply them,
        so the machine's transitions and the laboratory's rules are the same door rather than two.
        """
        if action in {"verify", "release"}:
            raise RuleViolation(
                "this move carries rules of its own; use verify or release",
                action=action,
                sample_id=sample_id,
            )
        before = self.get(sample_id)
        new_status = advance("sample", before.status, action)
        self.database.execute(
            "UPDATE samples SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, self.database.now_text(), sample_id),
        )
        after = self.get(sample_id)
        self.audit.record(
            actor=actor,
            action=f"sample.{action}",
            entity_type="sample",
            entity_id=sample_id,
            before={"status": before.status},
            after={"status": after.status},
        )
        return after

    def assign_site(self, *, actor: str, sample_id: str, site_code: str) -> Sample:
        """Attach a monitoring site to a sample that arrived without one.

        The site is what decides which permit limits apply, so it is set before
        the results are judged rather than after: a sample that is already
        released keeps the site it was reported under.
        """
        before = self.get(sample_id)
        if before.status in {"released", "archived", "disposed"}:
            raise RuleViolation(
                "a released sample keeps the site it was reported under",
                code=before.code,
                status=before.status,
            )
        site = require_found(
            self.database.query_one(
                "SELECT id, code, client_id FROM sites WHERE code = ?",
                (site_code.strip().upper(),),
            ),
            "no such site",
            code=site_code,
        )
        if site["client_id"] != before.client_id:
            raise RuleViolation(
                "the site belongs to another client", code=site["code"], sample=before.code
            )
        self.database.execute(
            "UPDATE samples SET site_id = ?, updated_at = ? WHERE id = ?",
            (site["id"], self.database.now_text(), sample_id),
        )
        after = self.get(sample_id)
        self.audit.record(
            actor=actor,
            action="sample.assign_site",
            entity_type="sample",
            entity_id=sample_id,
            before={"site_id": before.site_id},
            after={"site_id": after.site_id, "site": site["code"]},
        )
        return after

    def get(self, sample_id: str) -> Sample:
        validate_id("smp", sample_id)
        row = require_found(
            self.database.query_one("SELECT * FROM samples WHERE id = ?", (sample_id,)),
            "no such sample",
            sample_id=sample_id,
        )
        return sample_from_row(row)

    def by_code(self, code: str) -> Sample | None:
        row = row_by_code(self.database, table="samples", code=code)
        return None if row is None else sample_from_row(row)

    def by_code_or_fail(self, code: str) -> Sample:
        """The sample with this code, or the refusal every command that takes one shares.

        Four commands look a sample up by the code on the tube, and each carried its own copy
        of the same refusal; the message is part of the interface, so it lives here.
        """
        found = self.by_code(code.strip().upper())
        if found is None:
            raise NotFoundError("no such sample", code=code)
        return found

    def list(
        self, *, status: str | None = None, client_id: str | None = None, matrix: str | None = None
    ) -> list[Sample]:
        if matrix is not None and matrix not in MATRICES:
            raise InputError("unknown matrix", matrix=matrix, known=list(MATRICES))
        filters = {
            key: value
            for key, value in (
                ("status", status),
                ("client_id", client_id),
                ("matrix", matrix),
            )
            if value is not None
        }
        rows = filtered_rows(
            self.database, table="samples", filters=filters, order_by="sample_collected"
        )
        return [sample_from_row(row) for row in rows]
