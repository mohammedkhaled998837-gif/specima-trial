"""The tests whose hold time runs out before the day they are promised for.

Every method-analyte carries a hold time: how long the sample stays valid after it was collected.
Every ordered test carries a due date: the day the client was promised. The two are set in
different places and nothing compares them, so a test can be ordered for a date the method cannot
reach - the sample is out of hold before the bench is due to report it, and the result that finally
comes out is not defensible.

This reads the open tests and states the ones whose hold deadline falls before the due date, with
the gap in hours. The gap is the number to argue with: an hour is a scheduling problem, a week is an
order that should never have been taken.
"""

from datetime import timedelta
from typing import Any

from specima.clock import format_instant, parse_date, parse_instant
from specima.store.base import Database
from specima.store.lookup import client_id_by_code

OPEN_TESTS_SQL = """
    SELECT s.code AS sample,
           s.matrix AS matrix,
           s.collected_at AS collected_at,
           m.code AS method,
           a.code AS analyte,
           ma.hold_hours AS hold_hours,
           t.due_at AS due_at,
           t.status AS status,
           t.rush AS rush
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN analytes a ON a.id = ma.analyte_id
    WHERE t.status NOT IN ('released', 'cancelled')
      AND substr(t.ordered_at, 1, 10) <= ?
      AND (? IS NULL OR s.client_id = ?)
"""


def _deadline(collected_at: str, hold_hours: int) -> str:
    """The instant the sample stops being valid, from the collection time and the hold time."""
    return format_instant(parse_instant(collected_at) + timedelta(hours=hold_hours))


def hold_clash(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Open tests whose hold deadline falls before their due date, the widest gap first."""
    day = parse_date(at).isoformat()
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(OPEN_TESTS_SQL, (day, client_id, client_id)):
        deadline = _deadline(str(row["collected_at"]), int(str(row["hold_hours"])))
        due = str(row["due_at"])
        gap = int((parse_instant(due) - parse_instant(deadline)).total_seconds() // 3600)
        if gap <= 0:
            continue
        rows.append(
            {
                "sample": str(row["sample"]),
                "matrix": str(row["matrix"]),
                "method": str(row["method"]),
                "analyte": str(row["analyte"]),
                "collected_at": str(row["collected_at"]),
                "hold_deadline": deadline,
                "due_at": due,
                "gap_hours": gap,
                "rush": int(str(row["rush"])),
                "status": str(row["status"]),
            }
        )
    return sorted(rows, key=lambda item: (-int(item["gap_hours"]), str(item["sample"])))
