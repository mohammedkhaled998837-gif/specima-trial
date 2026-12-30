"""The records a sample is made of.

Kept apart from the repository that writes them for the same reason the store is
split by aggregate: the file that answers "what is a sample" should not also hold
the intake rules that accept or reject one, and the p90 file size is a real signal.

`store/samples.py` re-exports these names, so a caller keeps importing them from the
module that owns the aggregate.
"""

from __future__ import annotations

from typing import Any

from specima.records import Record, record

MATRICES = (
    "drinking_water",
    "surface_water",
    "groundwater",
    "wastewater",
    "soil",
    "sludge",
    "air",
    "waste",
)


@record
class Sample(Record):
    """One physical sample in the laboratory."""

    id: str
    code: str
    client_id: str
    site_id: str | None
    matrix: str
    collected_at: str
    received_at: str | None
    temperature_c: str | None
    sealed: bool
    status: str
    rejection_reason: str | None
    notes: str | None


def sample_from_row(row: Any) -> Sample:
    return Sample(
        id=row["id"],
        code=row["code"],
        client_id=row["client_id"],
        site_id=row["site_id"],
        matrix=row["matrix"],
        collected_at=row["collected_at"],
        received_at=row["received_at"],
        temperature_c=row["temperature_c"],
        sealed=bool(row["sealed"]),
        status=row["status"],
        rejection_reason=row["rejection_reason"],
        notes=row["notes"],
    )
