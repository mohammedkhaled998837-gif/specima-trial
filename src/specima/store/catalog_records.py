"""The records the catalog is made of.

Kept apart from the repository that writes them for the same reason the store is
split by aggregate: the file that answers "what is an analyte" should not also hold
the creates that audit one, and the p90 file size is a real signal.

`store/catalog.py` re-exports these names, so a caller keeps importing them from the
module that owns the aggregate.
"""

from __future__ import annotations

from typing import Any

from specima.records import Record, record

CATALOG_TABLES = frozenset({"analytes", "methods", "method_analytes", "qc_materials"})


@record
class Analyte(Record):
    id: str
    code: str
    name: str
    default_unit: str


@record
class Method(Record):
    id: str
    code: str
    name: str
    technique: str
    instrument_id: str | None


@record
class MethodAnalyte(Record):
    id: str
    method_id: str
    analyte_id: str
    unit: str
    detection_limit: str
    reporting_limit: str
    hold_hours: int
    price_cents: int


def analyte_from_row(row: Any) -> Analyte:
    return Analyte(
        id=row["id"],
        code=row["code"],
        name=row["name"],
        default_unit=row["default_unit"],
    )


def method_from_row(row: Any) -> Method:
    """One method from one row.

    Both readers build the same record from the same table, so the shape of a
    method lives in one place rather than in each query that returns one.
    """
    return Method(
        id=row["id"],
        code=row["code"],
        name=row["name"],
        technique=row["technique"],
        instrument_id=row["instrument_id"],
    )
