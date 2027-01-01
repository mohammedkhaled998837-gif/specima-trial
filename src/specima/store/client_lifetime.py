"""Which clients are still buying, and which have gone quiet.

A client who has not been invoiced for six months has not necessarily left, but nobody in the
office can say either way from a revenue report: the month they last appeared in looks exactly
like the month before it. This module reads the whole invoice history per client - the first
invoice, the last, how many months apart they are, what the account has been worth and how long
it has been silent - so "who has gone quiet" is a row rather than a memory.

A draft was never sent and a voided invoice was never owed, so neither counts as work: a client
whose only document is a draft has not been invoiced at all.
"""

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.money_days import as_of

LIFETIME_SQL = """
    SELECT c.code AS client, c.name AS name, count(*) AS invoices,
           min(i.issue_date) AS first_on, max(i.issue_date) AS last_on,
           coalesce(sum(i.total_cents), 0) AS total_cents
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    WHERE i.status NOT IN ('draft', 'void')
    GROUP BY c.id
    ORDER BY last_on DESC, c.code
"""


def _months_between(first: str, last: str) -> int:
    """Whole months from one day to another, counted on the calendar, not on thirty days."""
    start = parse_date(first[:10])
    end = parse_date(last[:10])
    months = (end.year - start.year) * 12 + (end.month - start.month)
    return max(0, months + (1 if end.day >= start.day else 0))


def client_lifetime(database: Database, *, at: str, quiet_months: int = 6) -> list[dict[str, Any]]:
    """Every client that has ever been invoiced, with how long it has been quiet."""
    if quiet_months < 0:
        raise InputError("the quiet period cannot be negative", months=quiet_months)
    moment = parse_date(at[:10])
    rows: list[dict[str, Any]] = []
    for row in as_of(database, at, LIFETIME_SQL, ()):
        first = str(row["first_on"])
        last = str(row["last_on"])
        quiet = (moment - parse_date(last[:10])).days
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "invoices": int(str(row["invoices"])),
                "first_on": first,
                "last_on": last,
                "months_active": _months_between(first, last),
                "total_cents": int(str(row["total_cents"])),
                "days_quiet": quiet,
                "state": "quiet" if quiet > quiet_months * 31 else "active",
            }
        )
    return rows
