"""The tax a laboratory owes for a period, rate by rate.

A VAT return is not one number: it is a taxable base and a tax figure for each rate
the laboratory charged, and a credit note reverses both. So the report is built from
the documents that carry a date of their own:

* an invoice issued inside the window adds its net as base and its tax as tax;
* a credit note issued inside the window removes the net and the tax it reverses,
  split out of the gross amount by :func:`specima.domain.balance.split_tax`, which is
  the exact inverse of the rate the invoice was built with.

Drafts were never issued and voided invoices were never owed, so neither is in the
return. A credit note counts in the period it was issued in, even when it credits an
invoice from an earlier period, because that is when the tax it reverses changed.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from specima.clock import parse_date
from specima.domain.balance import split_tax
from specima.errors import InputError
from specima.store.base import Database
from specima.store.reports import day_window, fold_months

__all__ = ["vat_return"]


def _issued(database: Database, *, start: str, end: str) -> list[Any]:
    return database.query_all(
        """
        SELECT tax_rate_bp AS rate, count(*) AS invoices,
               coalesce(sum(net_cents), 0) AS net_cents,
               coalesce(sum(tax_cents), 0) AS tax_cents,
               coalesce(sum(total_cents), 0) AS total_cents
        FROM invoices
        WHERE status NOT IN ('void', 'draft')
          AND issue_date >= ? AND issue_date <= ?
        GROUP BY tax_rate_bp
        ORDER BY tax_rate_bp
        """,
        (start, end),
    )


def _credited(database: Database, *, start: str, end: str) -> dict[int, tuple[int, int]]:
    """Gross credits per rate, with the net and tax they reverse."""
    rows = database.query_all(
        """
        SELECT i.tax_rate_bp AS rate, count(*) AS credits,
               coalesce(sum(c.amount_cents), 0) AS credited_cents
        FROM credit_notes c
        JOIN invoices i ON i.id = c.invoice_id
        WHERE c.issued_on >= ? AND c.issued_on <= ?
        GROUP BY i.tax_rate_bp
        """,
        (start, end),
    )
    return {
        int(row["rate"]): (int(str(row["credits"])), int(str(row["credited_cents"])))
        for row in rows
    }


def _after_credits(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """A month or quarter row with the net and tax left after the credits issued in it."""
    return [
        {
            **entry,
            "net_after_credits_cents": int(entry["net_cents"]) - int(entry["credited_net_cents"]),
            "tax_after_credits_cents": int(entry["tax_cents"]) - int(entry["credited_tax_cents"]),
        }
        for entry in entries
    ]


def vat_return(database: Database, *, since: str, until: str) -> dict[str, Any]:
    """Taxable base and tax per rate for the documents dated inside the window.

    ``since`` and ``until`` are days, both included: a return is filed for a period
    of calendar days, and an invoice dated the last day of it belongs in it.
    """
    start = parse_date(since).isoformat()
    end = parse_date(until).isoformat()
    if end < start:
        raise InputError(
            "the return must end on or after the day it starts", **{"from": since, "to": until}
        )
    credit_rows = _credited(database, start=start, end=end)
    rates: list[dict[str, Any]] = []
    for row in _issued(database, start=start, end=end):
        rate = int(row["rate"])
        credits_count, credited_cents = credit_rows.pop(rate, (0, 0))
        credited_net, credited_tax = split_tax(credited_cents, rate) if credited_cents else (0, 0)
        net = int(str(row["net_cents"]))
        tax = int(str(row["tax_cents"]))
        rates.append(
            {
                "tax_rate_bp": rate,
                "invoices": int(str(row["invoices"])),
                "net_cents": net,
                "tax_cents": tax,
                "credits": credits_count,
                "credited_cents": credited_cents,
                "credited_net_cents": credited_net,
                "credited_tax_cents": credited_tax,
                "net_after_credits_cents": net - credited_net,
                "tax_after_credits_cents": tax - credited_tax,
            }
        )
    for rate, (credits_count, credited_cents) in sorted(credit_rows.items()):
        credited_net, credited_tax = split_tax(credited_cents, rate)
        rates.append(
            {
                "tax_rate_bp": rate,
                "invoices": 0,
                "net_cents": 0,
                "tax_cents": 0,
                "credits": credits_count,
                "credited_cents": credited_cents,
                "credited_net_cents": credited_net,
                "credited_tax_cents": credited_tax,
                "net_after_credits_cents": -credited_net,
                "tax_after_credits_cents": -credited_tax,
            }
        )
    rates.sort(key=lambda item: int(item["tax_rate_bp"]))
    totals = {
        field: sum(int(str(item[field])) for item in rates)
        for field in (
            "invoices",
            "net_cents",
            "tax_cents",
            "credits",
            "credited_cents",
            "credited_net_cents",
            "credited_tax_cents",
            "net_after_credits_cents",
            "tax_after_credits_cents",
        )
    }
    return {"from": start, "to": end, "rates": rates, "totals": totals}


def tax_by_month(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """The tax a return is filed for, month by month, with the credits that reversed it.

    A quarter's return is three months added together, and an office that cannot see the months
    cannot tell a bad quarter from a bad filing. Each row is one month of issued invoices and the
    credit notes issued inside it, both on their own dates. A month with neither is not listed.
    """
    start, end = day_window(since, until)
    months: dict[str, dict[str, Any]] = {}
    for row in database.query_all(
        """
        SELECT substr(i.issue_date, 1, 7) AS month, count(*) AS invoices,
               coalesce(sum(i.net_cents), 0) AS net_cents,
               coalesce(sum(i.tax_cents), 0) AS tax_cents
        FROM invoices i
        WHERE i.status NOT IN ('void', 'draft')
          AND i.issue_date >= ? AND i.issue_date <= ?
        GROUP BY month
        """,
        (start, end),
    ):
        months[str(row["month"])] = {
            "month": str(row["month"]),
            "invoices": int(str(row["invoices"])),
            "net_cents": int(str(row["net_cents"])),
            "tax_cents": int(str(row["tax_cents"])),
            "credits": 0,
            "credited_net_cents": 0,
            "credited_tax_cents": 0,
        }
    for row in database.query_all(
        """
        SELECT substr(n.issued_on, 1, 7) AS month, count(*) AS credits,
               coalesce(sum(n.net_cents), 0) AS credited_net_cents,
               coalesce(sum(n.tax_cents), 0) AS credited_tax_cents
        FROM credit_notes n
        WHERE n.issued_on >= ? AND n.issued_on <= ?
        GROUP BY month
        """,
        (start, end),
    ):
        entry = months.setdefault(
            str(row["month"]),
            {
                "month": str(row["month"]),
                "invoices": 0,
                "net_cents": 0,
                "tax_cents": 0,
                "credits": 0,
                "credited_net_cents": 0,
                "credited_tax_cents": 0,
            },
        )
        entry["credits"] = int(str(row["credits"]))
        entry["credited_net_cents"] = int(str(row["credited_net_cents"]))
        entry["credited_tax_cents"] = int(str(row["credited_tax_cents"]))
    ordered = sorted(months.values(), key=lambda item: str(item["month"]))
    return _after_credits(ordered)


TAX_QUARTER_FIELDS = (
    "invoices",
    "net_cents",
    "tax_cents",
    "credits",
    "credited_net_cents",
    "credited_tax_cents",
)


def tax_by_quarter(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """The tax a return is filed for, quarter by quarter, with the credits that reversed it.

    A quarterly return is the three months it is made of added together, so this folds
    :func:`tax_by_month` and subtracts the credits from the folded figures rather than
    running a third query. The month it was issued in stays the record; the quarter is the
    period the office files for.
    """
    months = tax_by_month(database, since=since, until=until)
    return _after_credits(fold_months(months, fields=TAX_QUARTER_FIELDS))
