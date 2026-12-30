"""Whether the laboratory is losing more work to rejections than it did a year ago.

A rejected sample is money the laboratory had already priced and did not earn: the tests were
ordered, the client agreed the price, and the sample arrived unfit. The rejections report counts
them and the reasons report says why; a month of the value says nothing on its own, because the work
is seasonal, so it is read against the same month a year earlier.

Each row is a month with the rejected samples, what their tests were worth, the same month a year
earlier and the change in basis points. A month that lost nothing a year ago has no change rather
than a full one, because there is no figure to be a percentage of.
"""

from typing import Any

from specima.store.base import Database
from specima.store.rejection_value import rejection_value
from specima.store.reports import prior_year_window

BASIS_POINTS = 10_000


def _lost_by_month(
    database: Database, *, since: str, until: str, client_code: str | None
) -> dict[str, tuple[int, int]]:
    totals: dict[str, tuple[int, int]] = {}
    for row in rejection_value(database, since=since, until=until, client_code=client_code):
        month = str(row["month"])
        samples, lost = totals.get(month, (0, 0))
        totals[month] = (samples + int(row["rejected_samples"]), lost + int(row["lost_cents"]))
    return totals


def rejection_pace(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per month: the rejected samples, what they were worth, and the same month a year earlier."""
    current = _lost_by_month(database, since=since[:10], until=until[:10], client_code=client_code)
    earlier_since, earlier_until = prior_year_window(since, until)
    earlier = _lost_by_month(
        database, since=earlier_since, until=earlier_until, client_code=client_code
    )
    rows: list[dict[str, Any]] = []
    for month in sorted(current):
        samples, lost = current[month]
        prior_month = f"{int(month[:4]) - 1}{month[4:]}"
        before_samples, before = earlier.get(prior_month, (0, 0))
        entry: dict[str, Any] = {
            "month": month,
            "prior_month": prior_month,
            "rejected_samples": samples,
            "lost_cents": lost,
            "prior_samples": before_samples,
            "prior_cents": before,
            "change_cents": lost - before,
        }
        if before > 0:
            entry["change_bp"] = (lost - before) * BASIS_POINTS // before
        rows.append(entry)
    return rows
