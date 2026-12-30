"""Whether the laboratory is writing off more than it did a year ago.

A write-off is the end of a debt: the money was billed, chased, given up on, and the ledger was told
to stop counting it. A quarter with two is a business; a quarter with twenty is a credit control
problem, and the month it starts is the month to look at. Counting them month by month hides it,
because the work grows too.

Each row is a month with the invoices written off, what they came to, what the same month cost a
year earlier, and the change in basis points. A month that wrote nothing off a year ago has no
change rather than a full one, because there is no figure to be a percentage of.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import prior_year_window
from specima.store.writeoff_report import write_offs_in_window

BASIS_POINTS = 10_000


def _written_off_by_month(
    database: Database, *, since: str, until: str, client_code: str | None
) -> dict[str, tuple[int, int]]:
    totals: dict[str, tuple[int, int]] = {}
    for row in write_offs_in_window(database, since=since, until=until, client_code=client_code):
        month = str(row["day"])[:7]
        invoices, amount = totals.get(month, (0, 0))
        totals[month] = (invoices + 1, amount + int(row["amount_cents"]))
    return totals


def writeoff_pace(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per month in the window: the invoices written off, what they cost, and last year's month."""
    current = _written_off_by_month(
        database, since=since[:10], until=until[:10], client_code=client_code
    )
    earlier_since, earlier_until = prior_year_window(since, until)
    earlier = _written_off_by_month(
        database, since=earlier_since, until=earlier_until, client_code=client_code
    )
    rows: list[dict[str, Any]] = []
    for month in sorted(current):
        invoices, written_off = current[month]
        prior_month = f"{int(month[:4]) - 1}{month[4:]}"
        before_invoices, before = earlier.get(prior_month, (0, 0))
        entry: dict[str, Any] = {
            "month": month,
            "prior_month": prior_month,
            "invoices": invoices,
            "written_off_cents": written_off,
            "prior_invoices": before_invoices,
            "prior_cents": before,
            "change_cents": written_off - before,
        }
        if before > 0:
            entry["change_bp"] = (written_off - before) * BASIS_POINTS // before
        rows.append(entry)
    return rows
