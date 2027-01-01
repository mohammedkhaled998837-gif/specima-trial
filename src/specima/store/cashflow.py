"""Cash flow: what was billed, what was credited and what actually arrived, by month.

`revenue_by_client` answers what a client owes and `report vat` answers what the tax office
is owed; neither says whether the money came in. This is the third question a month-end
asks: what did we invoice, what did we give back, and what landed in the bank.

The three figures are counted from the documents by their own dates, which is the same rule
the statement and the return use, so the three reports cannot disagree about which month a
document belongs to. A month with no activity is left out rather than printed as a row of
zeroes: a gap is a month the laboratory did nothing in, not a month the report failed on.
"""

from __future__ import annotations

from typing import Any

from specima.store.base import Database
from specima.store.money_days import movements
from specima.store.reports import day_window


def _monthly(
    database: Database, start: str, end: str, client_code: str | None
) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    client_id = None
    if client_code is not None:
        client_id = str(
            database.scalar("SELECT id FROM clients WHERE code=?", (client_code.strip().upper(),))
        )
    billed: dict[str, int] = {}
    notes: dict[str, int] = {}
    cash: dict[str, int] = {}
    for m in movements(database, since=start, until=end, client_id=client_id):
        month = m["day"][:7]
        for values, field in ((billed, "billed"), (notes, "credited"), (cash, "cash")):
            if m[field]:
                values[month] = values.get(month, 0) + m[field]
    return billed, notes, cash


__all__ = ["cashflow", "collections_by_month"]


def cashflow(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Invoiced, credited and received per month, oldest month first, in cents.

    ``since`` and ``until`` are days and both are included. The last column is what the
    receipts after refunds and reversals, less the credit notes issued. The bank
    movement alone is received_cents. A credit note never moves cash.
    """
    start, end = day_window(since, until)
    invoiced, credited, received = _monthly(database, start, end, None)
    months = sorted(set(invoiced) | set(credited) | set(received))
    return [
        {
            "month": month,
            "invoiced_cents": invoiced.get(month, 0),
            "credited_cents": credited.get(month, 0),
            "received_cents": received.get(month, 0),
            "net_cents": received.get(month, 0) - credited.get(month, 0),
        }
        for month in months
    ]


def collections_by_month(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Invoiced against collected per month, with the share of the bill that came in.

    The cash-flow report answers what the month did to the bank; this answers the harder
    question a manager asks - of what we billed that month, how much has been paid - and the
    two are different because a client pays March's invoice in April. The rate is collected
    over invoiced in basis points, and it is left out for a month that billed nothing rather
    than reported as a hundred percent of zero.
    """
    start, end = day_window(since, until)
    invoiced, _, collected = _monthly(database, start, end, client_code)
    months = sorted(set(invoiced) | set(collected))
    return [
        {
            "month": month,
            "invoiced_cents": invoiced.get(month, 0),
            "collected_cents": collected.get(month, 0),
            "rate_bp": (
                round(10_000 * collected.get(month, 0) / invoiced[month])
                if invoiced.get(month, 0)
                else None
            ),
        }
        for month in months
    ]
