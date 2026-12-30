"""How often the bench asks for more time, and how often it gets it.

A hold window is the promise the laboratory made when it accepted the sample: the test has to be
run before the hold expires or the result is not worth reporting. When the bench cannot make it,
somebody asks for more hours - and whether that request is granted is a decision nobody was
counting. This module counts it: per month, the requests, the ones approved, the ones refused, and
the hours granted, so the argument about extending a hold starts from a record.

The month is the month the request was made, not the month it was decided: a request that sat on
a desk for a week belongs to the week it was raised in.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_after, day_window

EXTENSION_SQL = """
    SELECT substr(e.requested_at, 1, 7) AS month, count(*) AS requested,
           sum(CASE WHEN e.status = 'approved' THEN 1 ELSE 0 END) AS approved,
           sum(CASE WHEN e.status = 'refused' THEN 1 ELSE 0 END) AS refused,
           sum(CASE WHEN e.status = 'approved' THEN e.requested_hours ELSE 0 END) AS hours_granted
    FROM hold_extensions e
    WHERE e.requested_at >= ? AND e.requested_at < ?
    GROUP BY month
    ORDER BY month
"""


def hold_extensions_by_month(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Hold extensions asked for in the window, month by month, with what was decided."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(EXTENSION_SQL, (start, day_after(end))):
        requested = int(str(row["requested"]))
        approved = int(str(row["approved"]))
        rows.append(
            {
                "month": str(row["month"]),
                "requested": requested,
                "approved": approved,
                "refused": int(str(row["refused"])),
                "hours_granted": int(str(row["hours_granted"])),
                "granted_bp": 0 if requested == 0 else approved * 10_000 // requested,
            }
        )
    return rows


REASON_SQL = """
    SELECT substr(e.requested_at, 1, 7) AS month,
           e.reason AS reason,
           count(*) AS requested,
           sum(CASE WHEN e.status = 'approved' THEN 1 ELSE 0 END) AS approved,
           sum(CASE WHEN e.status = 'refused' THEN 1 ELSE 0 END) AS refused,
           sum(e.requested_hours) AS hours_asked
    FROM hold_extensions e
    WHERE e.requested_at >= ? AND e.requested_at < ?
    GROUP BY month, e.reason
    ORDER BY month, requested DESC, reason
"""


def hold_extension_reasons(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and reason: the extensions asked for, the decisions, and the hours asked for.

    The month-level report says how often the bench runs out of hold time; this says why, in the
    words the person asking typed. A reason that keeps coming back is either a method whose hold
    window is too short for the queue or a client whose samples arrive late, and the two need
    different answers.
    """
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(REASON_SQL, (start, day_after(end))):
        requested = int(str(row["requested"]))
        approved = int(str(row["approved"]))
        rows.append(
            {
                "month": str(row["month"]),
                "reason": str(row["reason"]),
                "requested": requested,
                "approved": approved,
                "refused": int(str(row["refused"])),
                "hours_asked": int(str(row["hours_asked"])),
                "granted_bp": 0 if requested == 0 else approved * 10_000 // requested,
            }
        )
    return rows
