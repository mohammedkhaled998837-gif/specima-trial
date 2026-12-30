"""The audit trail.

Every mutation in Specima records who did it, what they did, and the record on
both sides of the change. The actor is an attribution, not an authentication:
the CLI takes it from the caller and stores it, and SECURITY.md says so plainly
rather than pretending the tool knows who is at the keyboard.

The trail is append-only. Nothing here updates or deletes an entry, and the
schema has no code path that could.
"""

import json
from typing import Any

from specima.errors import InputError
from specima.ids import new_id
from specima.records import Record, record
from specima.store.db import Database
from specima.store.validation import require_text


@record
class AuditEntry(Record):
    """One recorded change."""

    id: str
    at: str
    actor: str
    action: str
    entity_type: str
    entity_id: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class AuditLog:
    """Writes and reads audit entries for one database."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def record(
        self,
        *,
        actor: str,
        action: str,
        entity_type: str,
        entity_id: str,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
    ) -> str:
        """Append one entry and return its identifier."""
        clean_actor = require_text(actor, "actor")
        clean_action = require_text(action, "action")
        clean_type = require_text(entity_type, "entity_type")
        clean_id = require_text(entity_id, "entity_id")
        entry_id = new_id("aud", clock=self.database.clock)
        self.database.execute(
            """
            INSERT INTO audit_entries (
                id, at, actor, action, entity_type, entity_id, before_json, after_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id,
                self.database.now_text(),
                clean_actor,
                clean_action,
                clean_type,
                clean_id,
                None if before is None else json.dumps(before, sort_keys=True),
                None if after is None else json.dumps(after, sort_keys=True),
            ),
        )
        return entry_id

    def for_entity(self, entity_type: str, entity_id: str) -> list[AuditEntry]:
        rows = self.database.query_all(
            """
            SELECT id, at, actor, action, entity_type, entity_id, before_json, after_json
            FROM audit_entries
            WHERE entity_type = ? AND entity_id = ?
            ORDER BY at, rowid
            """,
            (entity_type, entity_id),
        )
        return [_from_row(row) for row in rows]

    def recent(self, limit: int = 50) -> list[AuditEntry]:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            raise InputError("limit must be a positive whole number", limit=repr(limit))
        rows = self.database.query_all(
            """
            SELECT id, at, actor, action, entity_type, entity_id, before_json, after_json
            FROM audit_entries
            ORDER BY at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        )
        return [_from_row(row) for row in rows]


def _from_row(row: Any) -> AuditEntry:
    return AuditEntry(
        id=row["id"],
        at=row["at"],
        actor=row["actor"],
        action=row["action"],
        entity_type=row["entity_type"],
        entity_id=row["entity_id"],
        before=None if row["before_json"] is None else json.loads(row["before_json"]),
        after=None if row["after_json"] is None else json.loads(row["after_json"]),
    )
