"""How long each invoice took to be settled, invoice by invoice.

DSO says how long the book takes to pay on average, and an average hides the invoice that took four
months behind twenty that took a week. This lists the invoices of a window with the day each was
settled and how long that took, so the office can see the outliers the average is carrying.

An invoice is settled when its last live allocation's payment arrived, which is the same rule the
chase report uses: a reversed payment puts the invoice back among the ones that have not paid. An
invoice still open on the report day is listed with no settlement day and its age so far.
"""

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of
from specima.store.reports import day_window

SETTLEMENT_SQL = """
    SELECT i.number AS invoice,
           c.code AS client,
           c.name AS name,
           i.issue_date AS issue_date,
           i.total_cents AS total_cents,
           i.paid_cents AS paid_cents,
           i.credited_cents AS credited_cents,
           (SELECT max(p.received_on) FROM payment_allocations a
              JOIN payments p ON p.id = a.payment_id
             WHERE a.invoice_id = i.id AND p.status <> 'reversed'
               AND a.reversed_at IS NULL) AS paid_on
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    WHERE i.issue_date >= ? AND i.issue_date <= ?
      AND i.status <> 'draft'
      AND (? IS NULL OR c.id = ?)
    ORDER BY i.issue_date, i.number
"""


def settlement_days(
    database: Database,
    *,
    since: str,
    until: str,
    at: str,
    client_code: str | None = None,
    min_days: int = 0,
) -> list[dict[str, Any]]:
    """Invoices issued in the window, the day each was settled, and how long that took.

    ``days`` is the wait for a settled invoice and the age so far for one that is not, which is why
    the row carries ``settled``: a list that mixed the two without saying so would read as if every
    invoice had been paid. ``min_days`` keeps the slow ones, which is the list the office acts on.
    """
    if isinstance(min_days, bool) or not isinstance(min_days, int) or min_days < 0:
        raise InputError("the minimum wait must be a whole number of days", days=repr(min_days))
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    day = parse_date(at[:10])
    rows: list[dict[str, Any]] = []
    for row in as_of(database, day.isoformat(), SETTLEMENT_SQL, (start, end, client_id, client_id)):
        issued = parse_date(str(row["issue_date"]))
        settled_on = str(row["paid_on"] or "")
        waited = (parse_date(settled_on) - issued).days if settled_on else (day - issued).days
        if waited < min_days:
            continue
        rows.append(
            {
                "invoice": str(row["invoice"]),
                "client": str(row["client"]),
                "name": str(row["name"]),
                "issued_on": str(row["issue_date"]),
                "settled_on": settled_on,
                "settled": "yes" if settled_on else "no",
                "days": waited,
                "total_cents": int(str(row["total_cents"])),
                "paid_cents": int(str(row["paid_cents"])),
            }
        )
    return sorted(rows, key=lambda row: (-int(row["days"]), str(row["invoice"])))
