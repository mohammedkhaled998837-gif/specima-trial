"""The tax a laboratory owes for a period, rate by rate.

An issue adds its saved net and tax. A void reverses that split on its own day.
Each credit contributes its saved net and tax on the day of the note. Drafts
and cancellations of drafts never enter the return.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from specima.clock import parse_date
from specima.domain.balance import split_tax
from specima.errors import InputError
from specima.store.base import Database
from specima.store.money_days import movements
from specima.store.reports import day_window, fold_months

__all__ = ["vat_return"]


def _tax(database: Database, start: str, end: str, *, by_rate: bool) -> list[dict[str, Any]]:
    """Sum the actual splits. Splitting the combined gross again loses rounding cents."""
    groups: dict[Any, dict[str, Any]] = {}
    for m in movements(database, since=start, until=end):
        if m["kind"] not in ("invoice", "credit", "void"):
            continue
        key = m["rate"] if by_rate else m["day"][:7]
        row = groups.setdefault(
            key,
            {"tax_rate_bp" if by_rate else "month": key, **dict.fromkeys(TAX_QUARTER_FIELDS, 0)},
        )
        if m["kind"] == "credit":
            row["credits"] += 1
            net, tax = -m["net"], -m["tax"]
            if net + tax != m["credited"]:
                net, tax = split_tax(m["credited"], m["rate"])
            row["credited_net_cents"] += net
            row["credited_tax_cents"] += tax
        else:
            row["invoices"] += m["units"]
            row["net_cents"] += m["net"]
            row["tax_cents"] += m["tax"]
        if by_rate:
            row["credited_cents"] = row["credited_net_cents"] + row["credited_tax_cents"]
    return _after_credits([groups[k] for k in sorted(groups)])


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
    rates = _tax(database, start, end, by_rate=True)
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
    return _tax(database, start, end, by_rate=False)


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
