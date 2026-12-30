"""The results whose dilution pushed the reporting limit above the permit limit.

A sample that had to be diluted reports its result multiplied back up, and the price of the dilution
is a reporting limit multiplied by the same factor: a tenfold dilution on a method that reports to
0.1 reports to 1.0. When that diluted limit is above the permit limit for the analyte, the result
cannot prove anything: a value below the permit limit is indistinguishable from the noise of the
dilution, and the certificate carries a number that reads as compliance without being evidence of
it.

This states those results, with the dilution, the limit the method reports to after it, the permit
limit in force on the collection date and the gap between them. Only a result that was released is
read: an entered value is not yet the laboratory's answer.
"""

from decimal import Decimal, InvalidOperation
from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

DILUTED_SQL = """
    SELECT s.code AS sample,
           s.collected_at AS collected_at,
           a.code AS analyte,
           m.code AS method,
           ma.unit AS unit,
           ma.reporting_limit AS reporting_limit,
           r.dilution_factor AS dilution,
           pl.upper_value AS upper_value,
           pl.unit AS limit_unit
    FROM results r
    JOIN sample_tests st ON st.id = r.sample_test_id
    JOIN samples s ON s.id = st.sample_id
    JOIN method_analytes ma ON ma.id = st.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN analytes a ON a.id = ma.analyte_id
    JOIN permit_limits pl
      ON pl.site_id = s.site_id
     AND pl.analyte_id = a.id
     AND pl.effective_from <= substr(s.collected_at, 1, 10)
     AND (pl.effective_to IS NULL OR pl.effective_to >= substr(s.collected_at, 1, 10))
    WHERE r.status = 'released'
      AND r.dilution_factor > 1
      AND pl.comparison = 'max'
      AND substr(s.collected_at, 1, 10) BETWEEN ? AND ?
    ORDER BY s.collected_at, s.code, a.code
"""


def _number(text: Any) -> Decimal | None:
    try:
        return Decimal(str(text))
    except (InvalidOperation, ValueError):
        return None


def dilution_limit(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Released, diluted results whose diluted reporting limit is above the permit limit."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(DILUTED_SQL, (start, end)):
        reporting = _number(row["reporting_limit"])
        permit = _number(row["upper_value"])
        if reporting is None or permit is None:
            continue
        diluted = reporting * int(str(row["dilution"]))
        if diluted <= permit:
            continue
        rows.append(
            {
                "sample": str(row["sample"]),
                "collected_at": str(row["collected_at"]),
                "analyte": str(row["analyte"]),
                "method": str(row["method"]),
                "unit": str(row["unit"]),
                "dilution": int(str(row["dilution"])),
                "reporting_limit": str(row["reporting_limit"]),
                "diluted_limit": f"{diluted.normalize():f}",
                "permit_limit": str(row["upper_value"]),
                "unit_matches": str(row["unit"]) == str(row["limit_unit"]),
                "gap": f"{(diluted - permit).normalize():f}",
            }
        )
    return rows
