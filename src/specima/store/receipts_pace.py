"""Whether the money is arriving faster than it did a year ago.

A month's collections on their own say nothing: the same figure is growth in a quiet year and a
collapse in a busy one. The office reads them against the same month last year, because the work is
seasonal - the monitoring round lands in the same weeks every year - and a fall that would look like
a crisis beside last month is ordinary beside last March.

Each row is a month in the window with what was received, what the same month brought a year
earlier, and the change in basis points. A month with nothing received a year ago has no change
rather than a full one, because there is no figure to be a percentage of.
"""

from typing import Any

from specima.store.base import Database
from specima.store.payment_receipts import receipts_by_month_and_method
from specima.store.reports import prior_year_window

BASIS_POINTS = 10_000


def _received_by_month(database: Database, *, since: str, until: str) -> dict[str, int]:
    totals: dict[str, int] = {}
    for row in receipts_by_month_and_method(database, since=since, until=until):
        month = str(row["month"])
        totals[month] = totals.get(month, 0) + int(row["amount_cents"])
    return totals


def receipts_pace(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month in the window: what was received, what the same month last year brought."""
    current = _received_by_month(database, since=since[:10], until=until[:10])
    earlier_since, earlier_until = prior_year_window(since, until)
    earlier = _received_by_month(database, since=earlier_since, until=earlier_until)
    rows: list[dict[str, Any]] = []
    for month in sorted(current):
        received = current[month]
        prior_month = f"{int(month[:4]) - 1}{month[4:]}"
        before = earlier.get(prior_month, 0)
        entry: dict[str, Any] = {
            "month": month,
            "prior_month": prior_month,
            "received_cents": received,
            "prior_cents": before,
            "change_cents": received - before,
        }
        if before > 0:
            entry["change_bp"] = (received - before) * BASIS_POINTS // before
        rows.append(entry)
    return rows
