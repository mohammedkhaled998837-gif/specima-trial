"""How each account's billing moved from one quarter to the next.

The revenue reports say what each client was billed; none of them says whether that is more or
less than the quarter before, which is the first question asked of any account that has been with
the laboratory a while. This reads each client's quarters in the window and states the change
against the quarter before it, in basis points, so a fall from 40,000 to 30,000 and a fall from
4,000 to 3,000 read the same.

A client whose first quarter in the window has no earlier quarter is shown with no comparison
rather than a made-up one: the row exists, the change is empty, and the report says nothing it
does not know.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import ISSUED_IN_WINDOW, window_rows

GROWTH_SQL = f"""
    SELECT c.code AS client,
           c.name AS name,
           substr(i.issue_date, 1, 4) || '-Q'
             || ((cast(substr(i.issue_date, 6, 2) AS integer) + 2) / 3) AS quarter,
           sum(i.total_cents) AS invoiced_cents
    {ISSUED_IN_WINDOW}
    GROUP BY c.id, quarter
    ORDER BY c.code, quarter
"""


def client_growth(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and quarter: what was invoiced, and the change against the quarter before."""

    rows: list[dict[str, Any]] = []
    previous: dict[str, int] = {}
    for row in window_rows(
        database, since=since, until=until, client_code=client_code, sql=GROWTH_SQL
    ):
        client = str(row["client"])
        invoiced = int(str(row["invoiced_cents"] or 0))
        before = previous.get(client)
        rows.append(
            {
                "client": client,
                "name": str(row["name"]),
                "quarter": str(row["quarter"]),
                "invoiced_cents": invoiced,
                "previous_cents": 0 if before is None else before,
                "change_bp": None if not before else (invoiced - before) * 10_000 // before,
            }
        )
        previous[client] = invoiced
    return rows
