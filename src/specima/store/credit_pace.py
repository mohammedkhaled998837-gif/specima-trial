"""Whether the corrections are growing faster than the work.

A credit note is money given back: a re-run, a rejected sample, an early-settlement discount, a
pricing mistake. One a month is a business; five a week is a bench with a problem, and the month it
starts is the month the reason appears. Counting them month by month does not show that, because the
work grows too - so this reads each month against the same month a year earlier.

Each row is a month with the notes issued, what they came to, what the same month gave back last
year, and the change in basis points. A month that gave back nothing a year ago has no change rather
than a full one, because there is no figure to be a percentage of.
"""

from typing import Any

from specima.store.base import Database
from specima.store.credit_report import credit_notes_in_window
from specima.store.reports import prior_year_window

BASIS_POINTS = 10_000


def _credited_by_month(database: Database, *, since: str, until: str) -> dict[str, tuple[int, int]]:
    totals: dict[str, tuple[int, int]] = {}
    for row in credit_notes_in_window(database, since=since, until=until):
        month = str(row["issued_on"])[:7]
        notes, amount = totals.get(month, (0, 0))
        totals[month] = (notes + 1, amount + int(row["amount_cents"]))
    return totals


def credit_pace(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month in the window: the credit notes, what they came to, and the year-earlier month."""
    current = _credited_by_month(database, since=since[:10], until=until[:10])
    earlier_since, earlier_until = prior_year_window(since, until)
    earlier = _credited_by_month(database, since=earlier_since, until=earlier_until)
    rows: list[dict[str, Any]] = []
    for month in sorted(current):
        notes, credited = current[month]
        prior_month = f"{int(month[:4]) - 1}{month[4:]}"
        before_notes, before = earlier.get(prior_month, (0, 0))
        entry: dict[str, Any] = {
            "month": month,
            "prior_month": prior_month,
            "notes": notes,
            "credited_cents": credited,
            "prior_notes": before_notes,
            "prior_cents": before,
            "change_cents": credited - before,
        }
        if before > 0:
            entry["change_bp"] = (credited - before) * BASIS_POINTS // before
        rows.append(entry)
    return rows
