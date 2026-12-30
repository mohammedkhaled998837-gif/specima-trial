"""The catalog: what the laboratory can measure and what it charges.

Analytes are the substances; methods are the techniques that measure them; a
method analyte is the pair, carrying the unit, the detection limit, the hold
time and the catalog price. Control materials belong to a method, and their
control limits belong to a material-analyte pair, because the same material has
a different expected value for each analyte.

Every create is audited. A duplicate code is a conflict the caller can act on,
not a silent upsert.
"""

from typing import Any

from specima.domain.quantity import parse_decimal, plain, unit_from_text
from specima.errors import DuplicateError, InputError, NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.base import Repository
from specima.store.catalog_records import (
    CATALOG_TABLES,
    Analyte,
    Method,
    MethodAnalyte,
    analyte_from_row,
    method_from_row,
)
from specima.store.instruments import resolve
from specima.store.sqlident import table_name
from specima.store.validation import require_identifier, require_int_in_range, require_text

__all__ = ["CATALOG_TABLES", "Analyte", "CatalogRepository", "Method", "MethodAnalyte"]


class CatalogRepository(Repository):
    """Reads and writes the catalog, auditing every change."""

    def add_analyte(self, *, actor: str, code: str, name: str, unit: str) -> Analyte:
        clean_code = require_identifier(code, "analyte code", minimum=2, maximum=16)
        clean_name = require_text(name, "analyte name")
        clean_unit = unit_from_text(unit).symbol
        if self._by_code("analytes", clean_code) is not None:
            raise DuplicateError("an analyte with this code already exists", code=clean_code)
        analyte_id = new_id("ana", clock=self.database.clock)
        self.database.execute(
            """
            INSERT INTO analytes (id, code, name, default_unit, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (analyte_id, clean_code, clean_name, clean_unit, self.database.now_text()),
        )
        analyte = Analyte(analyte_id, clean_code, clean_name, clean_unit)
        self.audit.record(
            actor=actor,
            action="analyte.add",
            entity_type="analyte",
            entity_id=analyte_id,
            after=analyte.as_dict(),
        )
        return analyte

    def add_method(
        self, *, actor: str, code: str, name: str, technique: str, instrument_id: str | None = None
    ) -> Method:
        clean_code = require_identifier(code, "method code", minimum=2, maximum=24)
        clean_name = require_text(name, "method name")
        clean_technique = require_text(technique, "technique")
        if self._by_code("methods", clean_code) is not None:
            raise DuplicateError("a method with this code already exists", code=clean_code)
        if instrument_id is not None:
            instrument = resolve(self.database, instrument_id)
            if instrument.status != "active":
                raise RuleViolation(
                    "a method cannot be tied to an instrument that is not active",
                    instrument=instrument.code,
                    status=instrument.status,
                )
            instrument_id = instrument.id
        method_id = new_id("mth", clock=self.database.clock)
        self.database.execute(
            """
            INSERT INTO methods (id, code, name, technique, instrument_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                method_id,
                clean_code,
                clean_name,
                clean_technique,
                instrument_id,
                self.database.now_text(),
            ),
        )
        method = Method(method_id, clean_code, clean_name, clean_technique, instrument_id)
        self.audit.record(
            actor=actor,
            action="method.add",
            entity_type="method",
            entity_id=method_id,
            after=method.as_dict(),
        )
        return method

    def add_method_analyte(
        self,
        *,
        actor: str,
        method_code: str,
        analyte_code: str,
        unit: str,
        detection_limit: str,
        reporting_limit: str,
        hold_hours: int,
        price_cents: int,
    ) -> MethodAnalyte:
        method = self.method_by_code(method_code)
        analyte = self.analyte_by_code(analyte_code)
        clean_unit = unit_from_text(unit).symbol
        detection = parse_decimal(detection_limit)
        reporting = parse_decimal(reporting_limit)
        if reporting < detection:
            raise InputError(
                "the reporting limit cannot be below the detection limit",
                detection_limit=plain(detection),
                reporting_limit=plain(reporting),
            )
        require_int_in_range(hold_hours, "hold time", minimum=1, maximum=8760)
        require_int_in_range(price_cents, "price", minimum=0, maximum=10**9)
        existing = self.database.query_one(
            "SELECT id FROM method_analytes WHERE method_id = ? AND analyte_id = ?",
            (method.id, analyte.id),
        )
        if existing is not None:
            raise DuplicateError(
                "this method already covers this analyte",
                method=method.code,
                analyte=analyte.code,
            )
        method_analyte_id = new_id("mta", clock=self.database.clock)
        self.database.execute(
            """
            INSERT INTO method_analytes (
                id, method_id, analyte_id, unit, detection_limit, reporting_limit,
                hold_hours, price_cents, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                method_analyte_id,
                method.id,
                analyte.id,
                clean_unit,
                plain(detection),
                plain(reporting),
                hold_hours,
                price_cents,
                self.database.now_text(),
            ),
        )
        entry = MethodAnalyte(
            method_analyte_id,
            method.id,
            analyte.id,
            clean_unit,
            plain(detection),
            plain(reporting),
            hold_hours,
            price_cents,
        )
        self.audit.record(
            actor=actor,
            action="method_analyte.add",
            entity_type="method_analyte",
            entity_id=method_analyte_id,
            after=entry.as_dict(),
        )
        return entry

    def analytes(self) -> list[Analyte]:
        """Every analyte the laboratory can measure, by code."""
        rows = self.database.query_all("SELECT * FROM analytes ORDER BY code")
        return [analyte_from_row(row) for row in rows]

    def methods(self) -> list[Method]:
        """Every method, by code, with the instrument it runs on."""
        rows = self.database.query_all("SELECT * FROM methods ORDER BY code")
        return [method_from_row(row) for row in rows]

    def analyte_by_code(self, code: str) -> Analyte:
        row = self.database.query_one(
            "SELECT * FROM analytes WHERE code = ?", (code.strip().upper(),)
        )
        if row is None:
            raise NotFoundError("no such analyte", code=code)
        return Analyte(row["id"], row["code"], row["name"], row["default_unit"])

    def method_by_code(self, code: str) -> Method:
        row = self.database.query_one(
            "SELECT * FROM methods WHERE code = ?", (code.strip().upper(),)
        )
        if row is None:
            raise NotFoundError("no such method", code=code)
        return method_from_row(row)

    def method_analyte_id(self, method_code: str, analyte_code: str) -> str:
        method = self.method_by_code(method_code)
        analyte = self.analyte_by_code(analyte_code)
        row = self.database.query_one(
            "SELECT id FROM method_analytes WHERE method_id = ? AND analyte_id = ?",
            (method.id, analyte.id),
        )
        if row is None:
            raise NotFoundError(
                "this method does not cover this analyte", method=method.code, analyte=analyte.code
            )
        return str(row["id"])

    def _by_code(self, table: str, code: str) -> Any:
        safe = table_name(table, allowed=CATALOG_TABLES)
        return self.database.query_one(f"SELECT id FROM {safe} WHERE code = ?", (code,))  # nosec B608
