"""The control results that were run on a material past its expiry date.

A control material carries a lot and an expiry date, and a result from an expired lot says nothing
about the bench: the value may be right and the control still proves nothing, because the material
measured is not the material the limits were set on. It is the one quality failure that leaves no
trace in the verdicts, since an expired control usually passes.

This reads the control results in a window and states the ones entered after their material
expired, with the days past expiry. The window is the day the result was entered, not the day the
run started: the material is expired when the control is measured.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.reports import day_window

EXPIRED_SQL = """
    SELECT q.entered_at AS at,
           qc.code AS material,
           qc.lot AS lot,
           qc.expiry_on AS expiry_on,
           m.code AS method,
           a.code AS analyte,
           q.value AS value,
           q.verdict AS verdict,
           r.code AS run
    FROM qc_results q
    JOIN qc_materials qc ON qc.id = q.qc_material_id
    JOIN runs r ON r.id = q.run_id
    JOIN method_analytes ma ON ma.id = q.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN analytes a ON a.id = ma.analyte_id
    WHERE substr(q.entered_at, 1, 10) BETWEEN ? AND ?
      AND substr(qc.expiry_on, 1, 10) < substr(q.entered_at, 1, 10)
    ORDER BY q.entered_at, qc.code
"""


def qc_expired(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Control results run on an expired material, the oldest first."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(EXPIRED_SQL, (start, end)):
        expiry = str(row["expiry_on"])[:10]
        entered = str(row["at"])[:10]
        rows.append(
            {
                "at": str(row["at"]),
                "material": str(row["material"]),
                "lot": str(row["lot"]),
                "expiry_on": expiry,
                "days_past": (parse_date(entered) - parse_date(expiry)).days,
                "method": str(row["method"]),
                "analyte": str(row["analyte"]),
                "value": str(row["value"]),
                "verdict": str(row["verdict"]),
                "run": str(row["run"]),
            }
        )
    return rows
