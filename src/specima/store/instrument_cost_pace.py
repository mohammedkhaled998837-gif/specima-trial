"""Whether keeping the instruments working is costing more than it did a year ago.

Maintenance arrives as visits: a service contract, a repair, a calibration. A month's bill is a fact
and not a trend, and the quarter it lands in is usually the quarter the instrument broke. Read
against the same month a year earlier it says whether the bench is getting more expensive to keep
alive, which is the question the capital plan turns on.

Each row is a month with the service windows, what they cost, the same month a year earlier and the
change in basis points. A month that cost nothing a year ago has no change rather than a full one,
because there is no figure to be a percentage of.
"""

from typing import Any

from specima.store.base import Database
from specima.store.maintenance import maintenance_costs
from specima.store.reports import day_window, month_windows, prior_year_window

BASIS_POINTS = 10_000


def _cost_by_month(database: Database, *, since: str, until: str) -> dict[str, tuple[int, int]]:
    totals: dict[str, tuple[int, int]] = {}
    for start, end in month_windows(since, until):
        windows = 0
        cost = 0
        for row in maintenance_costs(database, since=start, until=end):
            windows += int(row["windows"])
            cost += int(row["cost_cents"])
        totals[start[:7]] = (windows, cost)
    return totals


def instrument_cost_pace(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month: the service windows, their cost, and the same month a year earlier."""
    start, end = day_window(since, until)
    current = _cost_by_month(database, since=start, until=end)
    earlier_since, earlier_until = prior_year_window(start, end)
    earlier = _cost_by_month(database, since=earlier_since, until=earlier_until)
    rows: list[dict[str, Any]] = []
    for month in sorted(current):
        windows, cost = current[month]
        prior_month = f"{int(month[:4]) - 1}{month[4:]}"
        before_windows, before = earlier.get(prior_month, (0, 0))
        entry: dict[str, Any] = {
            "month": month,
            "prior_month": prior_month,
            "windows": windows,
            "cost_cents": cost,
            "prior_windows": before_windows,
            "prior_cents": before,
            "change_cents": cost - before,
        }
        if before > 0:
            entry["change_bp"] = (cost - before) * BASIS_POINTS // before
        rows.append(entry)
    return rows
