"""The revenue reports: what was invoiced, by client and by period.

Split from the money reports for the same reason those are split from the operational
ones: the question "who owes us" and the question "how is the work trending" are read by
different people, and a module that answers both grows past what a reader holds at once.
"""

from typing import Any

from specima.store.base import Database
from specima.store.money_days import movements
from specima.store.reports import day_window, fold_months, posting_window


def _revenue(database: Database, start: str, end: str, *, by_client: bool) -> list[dict[str, Any]]:
    """Signed changes in the billed, credited and allocated columns, on their own days."""
    clients = {row["id"]: row for row in database.query_all("SELECT id,code,name FROM clients")}
    groups: dict[str, dict[str, Any]] = {}
    for m in movements(database, since=start, until=end):
        if m["invoice_id"] is None:
            continue
        client = clients[m["client_id"]]
        key = client["code"] if by_client else m["day"][:7]
        if key not in groups:
            labels = {"client": key, "name": client["name"]} if by_client else {"month": key}
            groups[key] = {**labels, **dict.fromkeys(REVENUE_FIELDS, 0)}
        row = groups[key]
        row["invoices"] += m["units"]
        row["total_cents"] += m["billed"]
        if m["kind"] != "credit":
            row["net_cents"] += m["net"]
            row["tax_cents"] += m["tax"]
        row["paid_cents"] += m["paid"]
        row["credited_cents"] += m["credited"]
        row["outstanding_cents"] += m["billed"] - m["credited"] - m["paid"]
    if by_client:
        return sorted(groups.values(), key=lambda r: (-r["total_cents"], r["client"]))
    return [groups[k] for k in sorted(groups)]


def revenue_by_client(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    start, end = posting_window(since, until)
    return _revenue(database, start[:10], end[:10], by_client=True)


def revenue_by_month(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    start, end = day_window(since, until)
    return _revenue(database, start, end, by_client=False)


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
