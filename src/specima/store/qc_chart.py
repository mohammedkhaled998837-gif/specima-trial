"""The control chart behind one method's quality: every point against the limits in force that day.

The run verdict says whether a run passed, and the control reports count the failures. Neither shows
the shape of the drift, which is what a chart is read for: a method that sits one standard deviation
above its mean for a month is still passing, and is the one to look at before it starts failing.

Each row is one control result with the mean and standard deviation that judged it and how far the
point sat from the mean in hundredths of a standard deviation. The limits are the ones in force on
the day the result was entered, not today's: a chart that re-reads old points against new limits
hides the day the limits were set.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

WARN_BP = 200
FAIL_BP = 300

CHART_SQL = """
    SELECT q.entered_at AS at,
           qc.code AS material,
           qc.level AS level,
           m.code AS method,
           a.code AS analyte,
           q.value AS value,
           q.verdict AS verdict,
           c.mean_value AS mean_value,
           c.sd_value AS sd_value
    FROM qc_results q
    JOIN qc_materials qc ON qc.id = q.qc_material_id
    JOIN method_analytes ma ON ma.id = q.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN analytes a ON a.id = ma.analyte_id
    JOIN control_limits c ON c.id = (
        SELECT x.id FROM control_limits x
        WHERE x.qc_material_id = q.qc_material_id
          AND x.method_analyte_id = q.method_analyte_id
          AND substr(x.effective_from, 1, 10) <= substr(q.entered_at, 1, 10)
        ORDER BY x.effective_from DESC, x.created_at DESC
        LIMIT 1
    )
    WHERE substr(q.entered_at, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR qc.code = ?)
      AND (? IS NULL OR a.code = ?)
    ORDER BY qc.code, m.code, a.code, q.entered_at, q.id
"""


def _flag(z_bp: int | None) -> str:
    if z_bp is None:
        return ""
    if abs(z_bp) >= FAIL_BP:
        return "fail"
    if abs(z_bp) >= WARN_BP:
        return "warn"
    return ""


def _z_bp(value: Decimal, mean: Decimal, sd: Decimal) -> int | None:
    """How far the point sits from the mean, in hundredths of a standard deviation."""
    if sd == 0:
        return None
    return int(((value - mean) / sd * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def qc_chart(
    database: Database, *, since: str, until: str, material: str | None, analyte: str | None
) -> list[dict[str, Any]]:
    """Every control result in the window, with the mean, SD and deviation that judged it."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(CHART_SQL, (start, end, material, material, analyte, analyte)):
        value = Decimal(str(row["value"]))
        mean = Decimal(str(row["mean_value"]))
        sd = Decimal(str(row["sd_value"]))
        z_bp = _z_bp(value, mean, sd)
        rows.append(
            {
                "at": str(row["at"]),
                "material": str(row["material"]),
                "level": str(row["level"]),
                "method": str(row["method"]),
                "analyte": str(row["analyte"]),
                "value": str(row["value"]),
                "mean": str(row["mean_value"]),
                "sd": str(row["sd_value"]),
                "z_bp": z_bp,
                "flag": _flag(z_bp),
                "verdict": str(row["verdict"]),
            }
        )
    return rows
