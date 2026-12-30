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
from specima.store.reports import day_window, sum_by_month

__all__ = ["cashflow", "collections_by_month"]


def cashflow(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Invoiced, credited and received per month, oldest month first, in cents.

    ``since`` and ``until`` are days and both are included. The last column is what the
    month did to the bank balance: what arrived, less what was credited back. It is not the
    month's profit - the cost of the work is not in this database - and it is named so that
    nobody reads it as one.
    """
    start, end = day_window(since, until)
    invoiced = sum_by_month(
        database,
        """
        SELECT substr(issue_date, 1, 7) AS month, coalesce(sum(total_cents), 0) AS amount
        FROM invoices
        WHERE status NOT IN ('void', 'draft') AND issue_date >= ? AND issue_date <= ?
        GROUP BY month
        """,
        (start, end),
    )
    credited = sum_by_month(
        database,
        """
        SELECT substr(issued_on, 1, 7) AS month, coalesce(sum(amount_cents), 0) AS amount
        FROM credit_notes WHERE issued_on >= ? AND issued_on <= ?
        GROUP BY month
        """,
        (start, end),
    )
    received = sum_by_month(
        database,
        """
        SELECT substr(received_on, 1, 7) AS month, coalesce(sum(amount_cents), 0) AS amount
        FROM payments WHERE status != 'reversed' AND received_on >= ? AND received_on <= ?
        GROUP BY month
        """,
        (start, end),
    )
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
    filter_clause = ""
    parameters: list[object] = [start, end]
    if client_code is not None:
        filter_clause = " AND client_id = (SELECT id FROM clients WHERE code = ?)"
        parameters.append(client_code.strip().upper())
    invoiced = sum_by_month(
        database,
        "SELECT substr(issue_date, 1, 7) AS month, coalesce(sum(total_cents), 0) AS amount"
        " FROM invoices WHERE status NOT IN ('void', 'draft')"
        " AND issue_date >= ? AND issue_date <= ?" + filter_clause + " GROUP BY month",  # nosec B608
        tuple(parameters),
    )
    collected = sum_by_month(
        database,
        "SELECT substr(received_on, 1, 7) AS month, coalesce(sum(amount_cents), 0) AS amount"
        " FROM payments WHERE status != 'reversed'"
        " AND received_on >= ? AND received_on <= ?" + filter_clause + " GROUP BY month",  # nosec B608
        tuple(parameters),
    )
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
