"""How long a client takes to pay, invoice by invoice.

Days sales outstanding is the one collection figure a client cannot argue with: for
each invoice that cash settled, the days between the day it was issued and the day
the last payment for it arrived. This module answers it per client for the invoices
that were settled inside a window, which is the question the office asks at the end
of a month - who paid quickly, and whose worst invoice is holding the average up.

Only cash settles an invoice here. An invoice cleared by a credit note or written
off did not take a payment, so counting it would report a collection that never
happened; a reversed payment did not stay, so it does not settle anything either.
"""

from __future__ import annotations

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_filter
from specima.store.money_days import as_of
from specima.store.reports import day_window


def days_to_pay(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: invoices settled in the window, the mean days and the worst one.

    ``settled`` counts invoices that cash paid in full, ``mean_days`` is the average
    from issue date to the day the last payment arrived, and ``worst_days`` names the
    invoice that took longest - because an average hides the one account that is the
    reason the figure is high.

    The window is inclusive of both days, and it is read on the settlement day: an
    invoice issued in March and paid in April belongs to April's figure, which is when
    the money arrived.
    """
    start, end = day_window(since, until)
    clauses = ["i.status = 'paid'", "i.paid_cents >= i.total_cents"]
    parameters: list[object] = []
    client_filter(database, clauses, parameters, client_code)
    rows = as_of(
        database,
        end,
        f"""
        SELECT i.number AS number, i.issue_date AS issue_date, c.code AS client,
               c.name AS name, max(p.received_on) AS settled_on
        FROM invoices i
        JOIN clients c ON c.id = i.client_id
        JOIN payment_allocations a ON a.invoice_id = i.id AND a.reversed_at IS NULL
        JOIN payments p ON p.id = a.payment_id AND p.status <> 'reversed'
        WHERE {" AND ".join(clauses)}
        GROUP BY i.id
        ORDER BY i.issue_date, i.number
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    totals: dict[str, dict[str, Any]] = {}
    for row in rows:
        settled_on = str(row["settled_on"])
        if settled_on < start or settled_on > end:
            continue
        days = (parse_date(settled_on) - parse_date(str(row["issue_date"]))).days
        entry = totals.setdefault(
            str(row["client"]),
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "settled": 0,
                "days": 0,
                "worst_days": -1,
                "worst_invoice": "",
            },
        )
        entry["settled"] = int(entry["settled"]) + 1
        entry["days"] = int(entry["days"]) + days
        if days > int(entry["worst_days"]):
            entry["worst_days"] = days
            entry["worst_invoice"] = str(row["number"])
    listed = [
        {
            "client": entry["client"],
            "name": entry["name"],
            "settled": int(entry["settled"]),
            "mean_days": round(int(entry["days"]) / int(entry["settled"])),
            "worst_days": int(entry["worst_days"]),
            "worst_invoice": entry["worst_invoice"],
        }
        for entry in totals.values()
    ]
    return sorted(listed, key=lambda row: (-int(row["mean_days"]), str(row["client"])))


def days_to_pay_by_month(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """The same collection figure per month, so a trend is visible without a spreadsheet.

    One month's days-to-pay is a number; twelve of them are a story about whether the office's
    chasing works. Invoices are grouped by the month the last payment arrived, which is when the
    money was collected, and each month carries its own mean and its own worst invoice.

    The rules are the ones :func:`days_to_pay` uses: only cash settles an invoice, a credit note
    or a write-off did not take a payment, and a reversed payment did not stay.
    """
    start, end = day_window(since, until)
    clauses = ["i.status = 'paid'", "i.paid_cents >= i.total_cents"]
    parameters: list[object] = []
    client_filter(database, clauses, parameters, client_code)
    rows = as_of(
        database,
        end,
        f"""
        SELECT i.number AS number, i.issue_date AS issue_date,
               max(p.received_on) AS settled_on
        FROM invoices i
        JOIN payment_allocations a ON a.invoice_id = i.id AND a.reversed_at IS NULL
        JOIN payments p ON p.id = a.payment_id AND p.status <> 'reversed'
        WHERE {" AND ".join(clauses)}
        GROUP BY i.id
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    months: dict[str, dict[str, Any]] = {}
    for row in rows:
        settled_on = str(row["settled_on"])
        if settled_on < start or settled_on > end:
            continue
        days = (parse_date(settled_on) - parse_date(str(row["issue_date"]))).days
        month = settled_on[:7]
        entry = months.setdefault(
            month,
            {"month": month, "settled": 0, "total_days": 0, "worst_days": 0, "worst_invoice": ""},
        )
        entry["settled"] = int(entry["settled"]) + 1
        entry["total_days"] = int(entry["total_days"]) + days
        if days > int(entry["worst_days"]):
            entry["worst_days"] = days
            entry["worst_invoice"] = str(row["number"])
    return [
        {
            "month": entry["month"],
            "settled": entry["settled"],
            "mean_days": int(entry["total_days"]) // int(entry["settled"]),
            "worst_days": entry["worst_days"],
            "worst_invoice": entry["worst_invoice"],
        }
        for entry in sorted(months.values(), key=lambda item: str(item["month"]))
    ]
