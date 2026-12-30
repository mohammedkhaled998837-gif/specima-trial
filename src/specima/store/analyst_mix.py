"""What each person did in a window: hand-overs, entries, checks and runs.

The verification report says whose queue is longest, which is the question the morning asks. This is
the other one: what the team actually did, split by the kind of work. A person whose window is all
hand-overs is at the counter, one whose window is all entries is at the bench, and one who checks
everything and enters nothing is doing the reviewing - and a team where nobody checks anything is a
finding the totals hide.

Each row is one person with the four counts and the total, the busiest first. The counts come from
the actor recorded on each row, so a person who did the work under two names is two people here, as
they are in the audit trail.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

MIX_SQL = """
    SELECT actor AS analyst,
           sum(custody) AS custody,
           sum(entered) AS entered,
           sum(verified) AS verified,
           sum(runs) AS runs
    FROM (
        SELECT actor AS actor, 1 AS custody, 0 AS entered, 0 AS verified, 0 AS runs
        FROM custody_events
        WHERE substr(at, 1, 10) BETWEEN ? AND ?
        UNION ALL
        SELECT entered_by AS actor, 0, 1, 0, 0
        FROM results
        WHERE substr(entered_at, 1, 10) BETWEEN ? AND ?
        UNION ALL
        SELECT verified_by AS actor, 0, 0, 1, 0
        FROM results
        WHERE verified_by IS NOT NULL
          AND substr(verified_at, 1, 10) BETWEEN ? AND ?
        UNION ALL
        SELECT analyst AS actor, 0, 0, 0, 1
        FROM runs
        WHERE substr(created_at, 1, 10) BETWEEN ? AND ?
    )
    WHERE actor IS NOT NULL
    GROUP BY actor
    ORDER BY analyst
"""


def analyst_mix(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per person: hand-overs, results entered, results checked and runs started."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(MIX_SQL, (start, end) * 4):
        custody = int(str(row["custody"]))
        entered = int(str(row["entered"]))
        verified = int(str(row["verified"]))
        runs = int(str(row["runs"]))
        rows.append(
            {
                "analyst": str(row["analyst"]),
                "custody": custody,
                "entered": entered,
                "verified": verified,
                "runs": runs,
                "total": custody + entered + verified + runs,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["total"]), str(item["analyst"])))
