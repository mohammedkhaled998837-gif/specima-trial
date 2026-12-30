"""How much of the window each instrument spent with nothing on it.

The load report says how many tests an instrument carried and the downtime report says how many days
it was in pieces; neither says the number the capital plan turns on, which is how many days it stood
there doing nothing at all. An instrument that carries a tenth of the work but never breaks still
costs its calibration, its service contract and its bench space.

This measures the window in days, then takes the days with a run started on them and the days it was
down, and states what is left: the idle days and the share of the window the instrument was working.
A day with a run on it counts as busy whether the run was long or short, because the question is
whether the bench needed the instrument, not how hard it worked while it had it.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.downtime import instrument_downtime
from specima.store.reports import day_window

INSTRUMENTS_SQL = """
    SELECT i.code AS instrument, i.name AS name, i.status AS status,
           count(DISTINCT r.id) AS runs,
           count(DISTINCT substr(r.created_at, 1, 10)) AS busy_days
    FROM instruments i
    LEFT JOIN runs r ON r.instrument_id = i.id
                    AND substr(r.created_at, 1, 10) BETWEEN ? AND ?
    GROUP BY i.id
    ORDER BY i.code
"""


def instrument_idle(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per instrument: the days worked, the days down, the days idle and the share worked."""
    start, end = day_window(since, until)
    window_days = (parse_date(end) - parse_date(start)).days + 1
    down = {
        str(row["instrument"]): int(row["days_down"])
        for row in instrument_downtime(database, since=start, until=end)
    }
    rows: list[dict[str, Any]] = []
    for row in database.query_all(INSTRUMENTS_SQL, (start, end)):
        code = str(row["instrument"])
        busy = int(str(row["busy_days"]))
        down_days = down.get(code, 0)
        idle = max(0, window_days - busy - down_days)
        rows.append(
            {
                "instrument": code,
                "name": str(row["name"]),
                "status": str(row["status"]),
                "runs": int(str(row["runs"])),
                "busy_days": busy,
                "down_days": down_days,
                "idle_days": idle,
                "window_days": window_days,
                "worked_bp": busy * 10_000 // window_days if window_days else 0,
            }
        )
    return sorted(rows, key=lambda item: (int(item["worked_bp"]), str(item["instrument"])))
