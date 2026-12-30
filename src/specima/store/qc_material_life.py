"""How much of the window each control lot covered, and how much of it is left.

A control lot is bought in one go and used until it expires, and the two numbers that decide whether
the next month is covered are how long the current lot has left and how fast it is being used up.
The quality reports count failures and the expiry report names the results taken past the date;
neither says how far a lot went.

This reads the control results in the window and states, per lot, the first and last use, the runs
it judged, the days it spanned and the days of shelf life left at the end of the window. A lot that
expired inside the window is marked, because the runs after that date are the ones the expiry report
names.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.reports import day_window

LOTS_SQL = """
    SELECT qc.code AS material,
           qc.lot AS lot,
           qc.level AS level,
           qc.expiry_on AS expiry_on,
           m.code AS method,
           count(DISTINCT q.run_id) AS runs,
           count(*) AS controls,
           min(q.entered_at) AS first_use,
           max(q.entered_at) AS last_use
    FROM qc_results q
    JOIN qc_materials qc ON qc.id = q.qc_material_id
    JOIN method_analytes ma ON ma.id = q.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE substr(q.entered_at, 1, 10) BETWEEN ? AND ?
    GROUP BY qc.id
    ORDER BY qc.code
"""


def qc_material_life(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per lot: the runs judged, the days spanned, and the shelf life left at the window end."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(LOTS_SQL, (start, end)):
        expiry = str(row["expiry_on"])[:10]
        first_use = str(row["first_use"])[:10]
        last_use = str(row["last_use"])[:10]
        rows.append(
            {
                "material": str(row["material"]),
                "lot": str(row["lot"]),
                "level": str(row["level"]),
                "method": str(row["method"]),
                "expiry_on": expiry,
                "first_use": first_use,
                "last_use": last_use,
                "days_spanned": (parse_date(last_use) - parse_date(first_use)).days,
                "runs": int(str(row["runs"])),
                "controls": int(str(row["controls"])),
                "days_left": (parse_date(expiry) - parse_date(end)).days,
                "expired_in_window": expiry <= end,
            }
        )
    return sorted(rows, key=lambda item: (int(item["days_left"]), str(item["material"])))
