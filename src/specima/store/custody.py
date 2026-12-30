"""Chain of custody: who had the sample, and what happened to it.

Every movement of a sample is a custody entry - received at the counter, stored,
handed to the bench, disposed of. It is the record an auditor follows when a
number is challenged, so it is written by the repository that moves the sample and
read back here, never reconstructed from the sample's current state.
"""

from typing import Any

from specima.clock import format_instant, parse_instant
from specima.errors import InputError, require_found
from specima.ids import new_id
from specima.records import record
from specima.store.base import Repository
from specima.store.reports import window
from specima.store.validation import clean_optional, require_text

CUSTODY_ACTIONS = ("relinquished", "received", "stored", "retrieved", "disposed")


@record
class CustodyEvent:
    """One hand-over in a sample's chain of custody."""

    id: str
    sample_id: str
    at: str
    actor: str
    action: str
    counterparty: str | None
    note: str | None


class CustodyRepository(Repository):
    """Writes and reads the custody trail of a sample.

    A custody entry names a sample, and this repository needs nothing from the
    sample but that it exists: asking the sample repository would make the two
    modules import each other, because moving a sample writes custody entries.
    """

    def _require_sample(self, sample_id: str) -> None:
        require_found(
            self.database.query_one("SELECT id FROM samples WHERE id = ?", (sample_id,)),
            "no such sample",
            sample_id=sample_id,
        )

    def add_custody(
        self,
        *,
        actor: str,
        sample_id: str,
        action: str,
        at: str,
        counterparty: str | None = None,
        note: str | None = None,
    ) -> CustodyEvent:
        self._require_sample(sample_id)
        if action not in CUSTODY_ACTIONS:
            raise InputError("unknown custody action", action=action, known=list(CUSTODY_ACTIONS))
        event_id = new_id("cst", clock=self.database.clock)
        self.database.execute(
            """
            INSERT INTO custody_events (id, sample_id, at, actor, action, counterparty, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                sample_id,
                format_instant(parse_instant(at)),
                require_text(actor, "actor"),
                action,
                clean_optional(counterparty, "counterparty"),
                clean_optional(note, "note"),
            ),
        )
        return self.custody_for(sample_id)[-1]

    def custody_for(self, sample_id: str) -> list[CustodyEvent]:
        rows = self.database.query_all(
            "SELECT * FROM custody_events WHERE sample_id = ? ORDER BY at, id", (sample_id,)
        )
        return [
            CustodyEvent(
                id=row["id"],
                sample_id=row["sample_id"],
                at=row["at"],
                actor=row["actor"],
                action=row["action"],
                counterparty=row["counterparty"],
                note=row["note"],
            )
            for row in rows
        ]


def custody_gaps(database: Any, *, since: str, until: str) -> list[dict[str, Any]]:
    """Samples collected in the window whose custody trail does not hold up.

    An auditor asks one question of the chain: can you show the sample was handed
    over and taken in? Three answers are findings rather than silence - no custody
    entry at all, entries that never record a receipt, and released work on a
    sample with no receipt. The report names the problem instead of counting
    events, because a count tells nobody what to fix.
    """
    start, end = window(since, until)
    rows = database.query_all(
        """
        SELECT s.id AS id, s.code AS code, s.status AS status,
               count(ce.id) AS events,
               coalesce(sum(CASE WHEN ce.action = 'received' THEN 1 ELSE 0 END), 0) AS receipts,
               (SELECT count(*) FROM sample_tests st
                 WHERE st.sample_id = s.id AND st.status = 'released') AS released
        FROM samples s
        LEFT JOIN custody_events ce ON ce.sample_id = s.id
        WHERE s.collected_at >= ? AND s.collected_at < ?
        GROUP BY s.id
        ORDER BY s.code
        """,
        (start, end),
    )
    gaps: list[dict[str, Any]] = []
    for row in rows:
        events = int(row["events"])
        receipts = int(row["receipts"])
        released = int(row["released"])
        problem = None
        if events == 0:
            problem = "no custody entry"
        elif released > 0 and receipts == 0:
            problem = "released without a receipt"
        elif receipts == 0:
            problem = "no receipt recorded"
        if problem is not None:
            gaps.append(
                {
                    "sample": str(row["code"]),
                    "status": str(row["status"]),
                    "events": events,
                    "receipts": receipts,
                    "released": released,
                    "problem": problem,
                }
            )
    return gaps
