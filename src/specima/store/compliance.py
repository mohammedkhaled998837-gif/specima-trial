"""Compliance: what a released result says about the site's permit limits.

A result is only judged against the limit that applied on the day the sample was
collected. A permit that changed last month does not retroactively turn an old
compliant sample into an exceedance, and today's limit is not used to judge last
year's monitoring round.

One query joins results to their analyte, then to the permit limit that was in
force for the sample's site and analyte on the collection date. The comparison
itself is the domain's, so the rules about non-detects and unit conversion are
the same ones the rest of the system uses.
"""

from decimal import Decimal
from typing import Any

from specima.domain.limits import Compliance, Limit, evaluate
from specima.domain.quantity import Measurement, Qualifier, plain, unit_from_text
from specima.errors import require_found
from specima.ids import validate_id
from specima.records import record
from specima.store.base import Database


@record
class LimitVerdict:
    """One released result judged against one limit."""

    sample_test_id: str
    analyte_code: str
    value: str
    unit: str
    qualifier: str
    comparison: str
    limit_text: str
    verdict: str

    @property
    def is_failure(self) -> bool:
        try:
            return Compliance(self.verdict).is_failure
        except ValueError:  # not_assessed is a verdict this report can print
            return False

    def as_dict(self) -> dict[str, Any]:
        return {
            "sample_test_id": self.sample_test_id,
            "analyte": self.analyte_code,
            "value": self.value,
            "unit": self.unit,
            "qualifier": self.qualifier,
            "comparison": self.comparison,
            "limit": self.limit_text,
            "verdict": self.verdict,
        }


def evaluate_sample(database: Database, sample_id: str) -> list[LimitVerdict]:
    """Judge every released result on a sample against its site's limits.

    Only a released result is judged. A result that was amended and not yet
    re-verified is a value the laboratory has withdrawn: judging it would report
    a number that is on its way out, and would let a withdrawn value sit in a
    compliance report beside the one that replaced it.
    """
    validate_id("smp", sample_id)
    sample = require_found(
        database.query_one("SELECT * FROM samples WHERE id = ?", (sample_id,)),
        "no such sample",
        sample_id=sample_id,
    )
    rows = database.query_all(
        """
        SELECT st.id AS sample_test_id, a.code AS analyte_code,
               r.value AS value, r.qualifier AS qualifier, ma.unit AS unit,
               pl.comparison AS comparison, pl.lower_value AS lower_value,
               pl.upper_value AS upper_value, pl.unit AS limit_unit,
               pl.effective_from AS effective_from
        FROM results r
        JOIN sample_tests st ON st.id = r.sample_test_id
        JOIN method_analytes ma ON ma.id = st.method_analyte_id
        JOIN analytes a ON a.id = ma.analyte_id
        LEFT JOIN permit_limits pl
               ON pl.site_id = ?
              AND pl.analyte_id = a.id
              AND pl.effective_from <= substr(?, 1, 10)
              AND (pl.effective_to IS NULL OR pl.effective_to >= substr(?, 1, 10))
        WHERE st.sample_id = ? AND r.status = 'released'
        ORDER BY a.code
        """,
        (sample["site_id"], sample["collected_at"], sample["collected_at"], sample_id),
    )
    verdicts: list[LimitVerdict] = []
    for row in rows:
        if row["comparison"] is None:
            verdicts.append(
                LimitVerdict(
                    sample_test_id=row["sample_test_id"],
                    analyte_code=row["analyte_code"],
                    value=str(row["value"]),
                    unit=row["unit"],
                    qualifier=row["qualifier"],
                    comparison="none",
                    limit_text="no limit in force",
                    verdict="not_assessed",
                )
            )
            continue
        limit = Limit(
            comparison=str(row["comparison"]),
            unit=unit_from_text(str(row["limit_unit"])),
            upper=None if row["upper_value"] is None else Decimal(str(row["upper_value"])),
            lower=None if row["lower_value"] is None else Decimal(str(row["lower_value"])),
        )
        measurement = Measurement(
            Decimal(str(row["value"])),
            unit_from_text(str(row["unit"])),
            Qualifier(str(row["qualifier"])),
        )
        outcome = evaluate(measurement, limit)
        verdicts.append(
            LimitVerdict(
                sample_test_id=row["sample_test_id"],
                analyte_code=row["analyte_code"],
                value=plain(measurement.value),
                unit=measurement.unit.symbol,
                qualifier=measurement.qualifier.value,
                comparison=limit.comparison,
                limit_text=_limit_text(limit),
                verdict=outcome.value,
            )
        )
    return verdicts


def _limit_text(limit: Limit) -> str:
    upper = "?" if limit.upper is None else plain(limit.upper)
    lower = "?" if limit.lower is None else plain(limit.lower)
    if limit.comparison == "max":
        return f"<= {upper} {limit.unit.symbol}"
    if limit.comparison == "min":
        return f">= {lower} {limit.unit.symbol}"
    return f"{lower}..{upper} {limit.unit.symbol}"
