"""The permit limits in force, and how much work has been judged against each one.

A permit limit is written for a site and an analyte with a date it starts and, sometimes, a date it
ends. The compliance report judges results against the limit in force on the day the sample was
collected, which is right, and leaves the reader unable to see the limits themselves: which ones are
live today, when each one started, and how much released work has been measured against it.

This states the limits in force on a day, one row per site and analyte, with the comparison, the
value and the number of released results collected while that limit was in force. A limit that has
never judged anything is worth a look before the next monitoring round.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import site_id_by_code

LIMITS_SQL = """
    SELECT sit.code AS site,
           sit.name AS site_name,
           a.code AS analyte,
           pl.comparison AS comparison,
           pl.lower_value AS lower_value,
           pl.upper_value AS upper_value,
           pl.unit AS unit,
           pl.effective_from AS effective_from,
           pl.effective_to AS effective_to,
           (SELECT count(*)
              FROM results r
              JOIN sample_tests t ON t.id = r.sample_test_id
              JOIN samples s ON s.id = t.sample_id
              JOIN method_analytes ma ON ma.id = t.method_analyte_id
             WHERE s.site_id = pl.site_id
               AND ma.analyte_id = pl.analyte_id
               AND r.status = 'released'
               AND substr(s.collected_at, 1, 10) >= substr(pl.effective_from, 1, 10)
               AND (pl.effective_to IS NULL
                    OR substr(s.collected_at, 1, 10) <= substr(pl.effective_to, 1, 10))) AS judged
    FROM permit_limits pl
    JOIN sites sit ON sit.id = pl.site_id
    JOIN analytes a ON a.id = pl.analyte_id
    WHERE substr(pl.effective_from, 1, 10) <= ?
      AND (pl.effective_to IS NULL OR substr(pl.effective_to, 1, 10) >= ?)
      AND (? IS NULL OR pl.site_id = ?)
    ORDER BY sit.code, a.code, pl.effective_from
"""


def _limit_text(comparison: str, lower: str | None, upper: str | None, unit: str) -> str:
    if comparison == "max":
        return f"<= {upper} {unit}"
    if comparison == "min":
        return f">= {lower} {unit}"
    return f"{lower} to {upper} {unit}"


def permit_limits(
    database: Database, *, at: str, site_code: str | None = None
) -> list[dict[str, Any]]:
    """The permit limits in force on a day, with the released results judged under each."""
    day = parse_date(at).isoformat()
    site_id = None if site_code is None else site_id_by_code(database, site_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(LIMITS_SQL, (day, day, site_id, site_id)):
        lower = None if row["lower_value"] is None else str(row["lower_value"])
        upper = None if row["upper_value"] is None else str(row["upper_value"])
        ended = row["effective_to"]
        rows.append(
            {
                "site": str(row["site"]),
                "site_name": str(row["site_name"]),
                "analyte": str(row["analyte"]),
                "limit": _limit_text(str(row["comparison"]), lower, upper, str(row["unit"])),
                "effective_from": str(row["effective_from"])[:10],
                "effective_to": "open" if ended is None else str(ended)[:10],
                "judged": int(str(row["judged"])),
            }
        )
    return rows
