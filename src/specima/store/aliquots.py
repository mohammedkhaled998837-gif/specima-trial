"""Aliquots: the parts one sample is split into for the bench.

A bottle that arrives at the counter feeds several methods, and each method gets
its own portion. Recording the split matters for two reasons: the analyst who
takes the tube is taking it off a named part, and a re-run six months later can
still say which part it came from.

A sample that was rejected or disposed has nothing left to split, so the split
refuses those states rather than creating parts of a sample that no longer
exists in the laboratory.
"""

from specima.domain.quantity import parse_decimal, plain
from specima.errors import InputError, RuleViolation, require_found
from specima.ids import new_id
from specima.records import Record, record
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.samples import SampleRepository

SPLITTABLE_STATES = frozenset(
    {"registered", "received", "in_testing", "resulted", "verified", "released"}
)
MAX_PARTS = 20
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


@record
class Aliquot(Record):
    """One part of a sample, with the label written on its tube."""

    id: str
    sample_id: str
    label: str
    volume_ml: str | None
    created_at: str
    created_by: str


def split_sample(
    database: Database,
    *,
    actor: str,
    sample_code: str,
    parts: int,
    volume_ml: str | None = None,
) -> list[Aliquot]:
    """Split a sample into ``parts`` labelled aliquots, all in one transaction."""
    if isinstance(parts, bool) or not isinstance(parts, int):
        raise InputError("parts must be a whole number", parts=repr(parts))
    if parts < 1 or parts > MAX_PARTS:
        raise InputError("a split takes between 1 and 20 parts", parts=parts, maximum=MAX_PARTS)
    sample = SampleRepository(database).by_code(sample_code)
    if sample is None:
        raise InputError("unknown sample code", sample=sample_code)
    if sample.status not in SPLITTABLE_STATES:
        raise RuleViolation(
            "this sample cannot be split in its current state",
            code=sample.code,
            status=sample.status,
        )
    existing = {aliquot.label for aliquot in aliquots_for(database, sample.id)}
    labels = [ALPHABET[index] for index in range(parts)]
    clashes = [label for label in labels if label in existing]
    if clashes:
        raise RuleViolation(
            "this sample already has aliquots with these labels",
            code=sample.code,
            labels=clashes,
        )
    clean_volume = None if volume_ml is None else plain(parse_decimal(volume_ml))
    created: list[Aliquot] = []
    for label in labels:
        aliquot_id = new_id("alq", clock=database.clock)
        database.execute(
            """
            INSERT INTO sample_aliquots (id, sample_id, label, volume_ml, created_at, created_by)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                aliquot_id,
                sample.id,
                label,
                clean_volume,
                database.now_text(),
                actor,
            ),
        )
        created.append(
            Aliquot(
                id=aliquot_id,
                sample_id=sample.id,
                label=label,
                volume_ml=clean_volume,
                created_at=database.now_text(),
                created_by=actor,
            )
        )
    AuditLog(database).record(
        actor=actor,
        action="sample.split",
        entity_type="sample",
        entity_id=sample.id,
        after={"labels": labels, "volume_ml": clean_volume},
    )
    return created


def aliquots_for(database: Database, sample_id: str) -> list[Aliquot]:
    """Every aliquot of one sample, by label."""
    rows = database.query_all(
        """
        SELECT id, sample_id, label, volume_ml, created_at, created_by
        FROM sample_aliquots
        WHERE sample_id = ?
        ORDER BY label
        """,
        (sample_id,),
    )
    return [
        Aliquot(
            id=row["id"],
            sample_id=row["sample_id"],
            label=row["label"],
            volume_ml=row["volume_ml"],
            created_at=row["created_at"],
            created_by=row["created_by"],
        )
        for row in rows
    ]


def aliquot_by_label(database: Database, sample_code: str, label: str) -> Aliquot:
    """One aliquot of a sample, by the label on its tube."""
    sample = SampleRepository(database).by_code(sample_code)
    if sample is None:
        raise InputError("unknown sample code", sample=sample_code)
    row = require_found(
        database.query_one(
            """
            SELECT id, sample_id, label, volume_ml, created_at, created_by
            FROM sample_aliquots WHERE sample_id = ? AND label = ?
            """,
            (sample.id, label.strip().upper()),
        ),
        "no such aliquot",
        sample=sample_code,
        label=label,
    )
    return Aliquot(
        id=row["id"],
        sample_id=row["sample_id"],
        label=row["label"],
        volume_ml=row["volume_ml"],
        created_at=row["created_at"],
        created_by=row["created_by"],
    )
