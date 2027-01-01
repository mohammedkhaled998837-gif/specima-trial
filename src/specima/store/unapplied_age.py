"""Money the office is sitting on, and how long it has been sitting there.

Cash that arrived and no invoice has claimed is the client's credit, and it is also work
someone has not done: an unapplied payment means an invoice that could have been settled
was not, and the client will ask why. `payment unapplied` lists them; this adds the one
figure that makes the list actionable - how many days each has been waiting - and puts the
oldest first.

The age is counted from the day the money arrived to the report day, in whole days, so a
payment received this morning is zero days old rather than one.
"""

from __future__ import annotations

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.payment_ledger import unapplied_payments


def unapplied_with_age(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every payment with something unapplied, oldest money first, with its age in days.

    A payment that arrived after the report day is not counted: on that day it had not
    happened yet, and a month-end reading has to stay what it was on the day.
    """
    day = parse_date(at[:10])
    rows: list[dict[str, Any]] = []
    for item in unapplied_payments(database, client_code=client_code, at=at):
        received = parse_date(str(item["received_on"]))
        if received > day:
            continue
        rows.append(
            {
                "client": str(item["client"]),
                "reference": str(item["reference"]),
                "received_on": str(item["received_on"]),
                "method": str(item["method"]),
                "days_held": (day - received).days,
                "unapplied_cents": int(item["unapplied_cents"]),
            }
        )
    return sorted(rows, key=lambda row: (-int(row["days_held"]), str(row["client"])))


def unapplied_by_client(
    database: Database, *, at: str, client_code: str | None = None, min_days: int = 0
) -> list[dict[str, Any]]:
    """The unapplied money added up per account, with the age of the oldest and newest of it.

    `report unapplied-age` lists the payments, which is what a clerk works through; this is the
    figure the credit controller asks for: how much of whose money is sitting in the account, how
    long the oldest of it has been there, and how many payments it took to build up. An account
    with several small unapplied payments is a client paying invoices that nobody matched, and it
    reads very differently from one payment of the same size.
    """
    if isinstance(min_days, bool) or not isinstance(min_days, int) or min_days < 0:
        raise InputError("the minimum age must be a whole number of days", days=repr(min_days))
    by_client: dict[str, dict[str, Any]] = {}
    for row in unapplied_with_age(database, at=at, client_code=client_code):
        code = str(row["client"])
        entry = by_client.setdefault(
            code,
            {
                "client": code,
                "payments": 0,
                "unapplied_cents": 0,
                "oldest_days": 0,
                "newest_days": int(row["days_held"]),
            },
        )
        entry["payments"] = int(entry["payments"]) + 1
        entry["unapplied_cents"] = int(entry["unapplied_cents"]) + int(row["unapplied_cents"])
        entry["oldest_days"] = max(int(entry["oldest_days"]), int(row["days_held"]))
        entry["newest_days"] = min(int(entry["newest_days"]), int(row["days_held"]))
    rows = [row for row in by_client.values() if int(row["oldest_days"]) >= min_days]
    return sorted(rows, key=lambda row: (-int(row["unapplied_cents"]), str(row["client"])))
