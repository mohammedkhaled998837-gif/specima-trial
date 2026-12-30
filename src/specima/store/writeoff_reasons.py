"""Why debts were given up on, month by month, with what each reason cost.

The write-off report lists the invoices one by one, which is what an accountant reconciles against;
it is not what a manager acts on. A month where four debts went for one reason is a credit-control
problem, and four for four different reasons is four decisions - and only the reasons grouped say
which month this was.

A write-off is dated by the credit note that cleared the debt, not by the moment the entry was made,
so a debt written off on the last day of a month stays in that month. A write-off with no reason
recorded is grouped under a name of its own rather than dropped, because a reason nobody wrote down
is itself something to fix.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import WRITTEN_OFF_IN_WINDOW, scope_and_rows

UNRECORDED = "no reason recorded"

REASONS_SQL = f"""
    SELECT substr(cn.issued_on, 1, 7) AS month,
           coalesce(nullif(trim(cn.reason), ''), ?) AS reason,
           count(*) AS writeoffs,
           sum(cn.amount_cents) AS written_cents
    {WRITTEN_OFF_IN_WINDOW}
    WHERE a.action = 'invoice.write_off'
      AND substr(cn.issued_on, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY month, reason
    ORDER BY month, written_cents DESC, reason
"""


def writeoff_reasons(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Write-offs in the window grouped by month and reason, the costliest reason first."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    for row in database.query_all(REASONS_SQL, (UNRECORDED, start, end, client_id, client_id)):
        rows.append(
            {
                "month": str(row["month"]),
                "reason": str(row["reason"]),
                "writeoffs": int(str(row["writeoffs"])),
                "written_cents": int(str(row["written_cents"] or 0)),
            }
        )
    return rows
