"""Whether the money owed is growing, month end by month end.

A receivable figure on one day is a photograph: the office cannot tell a month that has not been
chased from a year that has been slipping. Read at the end of every month it becomes a direction,
and the direction is what decides whether the collection calls are working.

Each row is a month end with the invoices still open, what they owe, how many are past their due
date, and the change on the month before. The balance is the one the aging report uses - total less
paid less credited, as it stood on that day - so the two tables agree.
"""

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_reports import open_invoices
from specima.store.reports import month_ends_back

BASIS_POINTS = 10_000


def receivable_trend(
    database: Database, *, at: str, months: int = 6, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per month end: the open invoices, what they owe, and the change on the month before."""
    if isinstance(months, bool) or not isinstance(months, int):
        raise InputError("the number of months must be whole", months=months)
    if months <= 0:
        raise InputError("the number of months must be positive", months=months)
    day = parse_date(at[:10])
    only = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    previous: int | None = None
    for month_end in month_ends_back(day, months):
        end = min(month_end, day)
        invoices = open_invoices(database, at=end.isoformat())
        if only is not None:
            invoices = [row for row in invoices if str(row["client_id"]) == only]
        owed = sum(int(row["outstanding_cents"]) for row in invoices)
        late = sum(1 for row in invoices if str(row["due_date"])[:10] < end.isoformat())
        entry: dict[str, Any] = {
            "month": end.isoformat()[:7],
            "invoices": len(invoices),
            "overdue": late,
            "outstanding_cents": owed,
        }
        if previous is not None:
            entry["change_cents"] = owed - previous
            if previous > 0:
                entry["change_bp"] = (owed - previous) * BASIS_POINTS // previous
        previous = owed
        rows.append(entry)
    return rows
