"""Whether the rush premium is growing, month by month, against the same month a year ago.

Rush work is billed as its own line, and a month of it says very little: the premium moves with the
work, and the work is seasonal. Read against the same month a year earlier it says whether clients
are asking for the queue to be jumped more often, which is what the premium is for, or whether the
desk is discounting it away.

Each row is a month with the premium billed, the ordinary billing beside it, the premium's share of
the month in basis points, the same month a year earlier and the change in the premium. A month with
no premium a year ago has no change rather than a full one.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import prior_year_window
from specima.store.rush_revenue import rush_revenue

BASIS_POINTS = 10_000


def _premium_by_month(
    database: Database, *, since: str, until: str, client_code: str | None
) -> dict[str, tuple[int, int]]:
    totals: dict[str, tuple[int, int]] = {}
    for row in rush_revenue(database, since=since, until=until, client_code=client_code):
        month = str(row["month"])
        premium, billed = totals.get(month, (0, 0))
        totals[month] = (
            premium + int(row["rush_cents"]),
            billed + int(row["base_cents"]) + int(row["rush_cents"]),
        )
    return totals


def rush_pace(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per month: the rush premium, its share of the billing, and the same month a year earlier."""
    current = _premium_by_month(
        database, since=since[:10], until=until[:10], client_code=client_code
    )
    earlier_since, earlier_until = prior_year_window(since, until)
    earlier = _premium_by_month(
        database, since=earlier_since, until=earlier_until, client_code=client_code
    )
    rows: list[dict[str, Any]] = []
    for month in sorted(current):
        premium, billed = current[month]
        prior_month = f"{int(month[:4]) - 1}{month[4:]}"
        before, _ = earlier.get(prior_month, (0, 0))
        entry: dict[str, Any] = {
            "month": month,
            "prior_month": prior_month,
            "rush_cents": premium,
            "billed_cents": billed,
            "share_bp": 0 if billed == 0 else premium * BASIS_POINTS // billed,
            "prior_cents": before,
            "change_cents": premium - before,
        }
        if before > 0:
            entry["change_bp"] = (premium - before) * BASIS_POINTS // before
        rows.append(entry)
    return rows
