"""Control materials and the limits a control result is judged against.

A control material is a bottle of known concentration with a lot number and an
expiry date; a control limit is the mean and standard deviation that the
laboratory established for that material on that method-analyte. They live
beside the catalog because they are created from a method, but they are bench
consumables rather than something the laboratory offers a client.
"""

from specima.clock import parse_date
from specima.domain.quantity import parse_decimal, plain
from specima.errors import DuplicateError, InputError, NotFoundError
from specima.ids import new_id, validate_id
from specima.store.catalog import CatalogRepository
from specima.store.validation import require_identifier, require_text

CONTROL_LEVELS = ("low", "normal", "high")


class ControlMaterialRepository(CatalogRepository):
    """Creates control materials and the limits that judge their results."""

    def add_control_material(
        self, *, actor: str, code: str, lot: str, level: str, method_code: str, expiry_on: str
    ) -> str:
        if level not in {"low", "normal", "high"}:
            raise InputError("unknown control level", level=level, known=["low", "normal", "high"])
        method = self.method_by_code(method_code)
        clean_code = require_identifier(code, "material code", minimum=2, maximum=24)
        if self._by_code("qc_materials", clean_code) is not None:
            raise DuplicateError(
                "a control material with this code already exists", code=clean_code
            )
        expires = parse_date(expiry_on).isoformat()
        material_id = new_id("qcm", clock=self.database.clock)
        self.database.execute(
            """
            INSERT INTO qc_materials (id, code, lot, level, method_id, expiry_on, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                material_id,
                clean_code,
                require_text(lot, "lot"),
                level,
                method.id,
                expires,
                self.database.now_text(),
            ),
        )
        self.audit.record(
            actor=actor,
            action="control_material.add",
            entity_type="qc_material",
            entity_id=material_id,
            after={"code": clean_code, "lot": lot, "level": level, "method": method.code},
        )
        return material_id

    def set_control_limits(
        self,
        *,
        actor: str,
        material_code: str,
        method_analyte_id: str,
        mean: str,
        sd: str,
        effective_from: str,
    ) -> str:
        material = self.database.query_one(
            "SELECT id, code FROM qc_materials WHERE code = ?", (material_code.strip().upper(),)
        )
        if material is None:
            raise NotFoundError("no such control material", code=material_code)
        validate_id("mta", method_analyte_id)
        clean_mean = parse_decimal(mean)
        clean_sd = parse_decimal(sd)
        if clean_sd <= 0:
            raise InputError("the standard deviation must be positive", sd=plain(clean_sd))
        starts = parse_date(effective_from).isoformat()
        limit_id = new_id("ctl", clock=self.database.clock)
        self.database.execute(
            """
            INSERT INTO control_limits (
                id, qc_material_id, method_analyte_id,
                mean_value, sd_value, effective_from, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                limit_id,
                material["id"],
                method_analyte_id,
                plain(clean_mean),
                plain(clean_sd),
                starts,
                self.database.now_text(),
            ),
        )
        self.audit.record(
            actor=actor,
            action="control_limits.set",
            entity_type="control_limit",
            entity_id=limit_id,
            after={"mean": plain(clean_mean), "sd": plain(clean_sd)},
        )
        return limit_id
