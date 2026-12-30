"""The revenue reports: what was invoiced, by client and by period.

Split from the money reports for the same reason those are split from the operational
ones: the question "who owes us" and the question "how is the work trending" are read by
different people, and a module that answers both grows past what a reader holds at once.
"""

from typing import Any

from specima.domain.balance import outstanding_cents
from specima.store.base import Database
from specima.store.reports import day_window, fold_months, window


def _invoice_figures(row: Any) -> dict[str, Any]:
    """One grouped invoice row as the figures every money report prints.

    The per-client and per-month revenue reports group the same query two ways, so the step
    from the row to the report's columns - and the balance rule behind outstanding - is
    written once here and the two reports differ only in what they group by.
    """
    total_cents = int(row["total_cents"])
    paid_cents = int(row["paid_cents"])
    credited_cents = int(row["credited_cents"])
    return {
        "invoices": int(row["invoices"]),
        "net_cents": int(row["net_cents"]),
        "tax_cents": int(row["tax_cents"]),
        "total_cents": total_cents,
        "paid_cents": paid_cents,
        "credited_cents": credited_cents,
        "outstanding_cents": outstanding_cents(
            total_cents=total_cents, paid_cents=paid_cents, credited_cents=credited_cents
        ),
    }


def revenue_by_client(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """What each client was invoiced, paid, credited and still owes.

    Invoices are counted by the day they were issued, because that is when the
    money became owed; the paid, credited and outstanding columns are read as
    they stand now, so the report answers "what has this client paid us" rather
    than "what had they paid by the end of the window".

    Voided invoices are excluded by name: a voided invoice was never owed, so it
    is not revenue and it is not a receivable. Outstanding is the balance rule's
    number (total - paid - credited), not a second subtraction written here.
    """
    start, end = window(since, until)
    rows = database.query_all(
        """
        SELECT c.code AS client, c.name AS name, count(*) AS invoices,
               coalesce(sum(i.net_cents), 0) AS net_cents,
               coalesce(sum(i.tax_cents), 0) AS tax_cents,
               coalesce(sum(i.total_cents), 0) AS total_cents,
               coalesce(sum(i.paid_cents), 0) AS paid_cents,
               coalesce(sum(i.credited_cents), 0) AS credited_cents
        FROM invoices i
        JOIN clients c ON c.id = i.client_id
        WHERE i.status NOT IN ('void', 'draft')
          AND i.issue_date >= ? AND i.issue_date <= ?
        GROUP BY c.id
        ORDER BY total_cents DESC, c.code
        """,
        (start[:10], end[:10]),
    )
    return [{"client": row["client"], "name": row["name"], **_invoice_figures(row)} for row in rows]


def revenue_by_month(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Invoiced, credited and still owed, month by month.

    The trend behind :func:`revenue_by_client`: the same figures grouped by the month an
    invoice was issued, so the office can see whether the work is growing and whether what it
    bills is being collected. A month with no invoice is not listed - an empty month is not a
    figure anybody reads.

    The rules are the client report's: a draft was never sent and a voided invoice was never
    owed, so neither is revenue.
    """
    start, end = day_window(since, until)
    rows = database.query_all(
        """
        SELECT substr(i.issue_date, 1, 7) AS month, count(*) AS invoices,
               coalesce(sum(i.net_cents), 0) AS net_cents,
               coalesce(sum(i.tax_cents), 0) AS tax_cents,
               coalesce(sum(i.total_cents), 0) AS total_cents,
               coalesce(sum(i.paid_cents), 0) AS paid_cents,
               coalesce(sum(i.credited_cents), 0) AS credited_cents
        FROM invoices i
        WHERE i.status NOT IN ('void', 'draft')
          AND i.issue_date >= ? AND i.issue_date <= ?
        GROUP BY month
        ORDER BY month
        """,
        (start, end),
    )
    return [{"month": row["month"], **_invoice_figures(row)} for row in rows]


BILLED_CENTS = ("net_cents", "tax_cents", "total_cents", "paid_cents")

REVENUE_FIELDS = ("invoices", *BILLED_CENTS, "credited_cents", "outstanding_cents")


def revenue_by_quarter(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Invoiced, credited and still owed, quarter by quarter.

    The figure a board asks for and the period a return is filed for: the months are the
    record and the quarter is three of them added, so this is :func:`revenue_by_month`
    folded rather than a second query with its own rules.
    """
    months = revenue_by_month(database, since=since, until=until)
    return fold_months(months, fields=REVENUE_FIELDS)
