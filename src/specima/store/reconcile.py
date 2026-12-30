"""The day's receipts against the statement line that is supposed to match them.

A reconciliation is one question asked in one place: the bank says this much arrived by this
route on this day, and the ledger says that much. The difference is the whole answer, and
it is almost never zero - a transfer fee, a payment booked a day late, a slip someone
forgot - so the report prints both figures, the difference and the payments behind the
ledger side, and leaves the judgement to the person holding the statement.

``tolerance_cents`` is what the office is willing to call a match without looking: a bank
fee on an incoming transfer is normal, and a report that refuses to close on one is a
report nobody uses.
"""

from __future__ import annotations

from typing import Any

from specima.store.base import Database
from specima.store.deposit_slip import deposit_slip
from specima.store.payments import PAYMENT_METHODS


def reconcile_day(
    database: Database, *, on: str, method: str, statement_cents: int, tolerance_cents: int = 0
) -> dict[str, Any]:
    """One day, one route: what the statement says, what the ledger says, and the gap.

    The ledger side is the same set the deposit slip carries - every payment received that
    day by that route, reversed ones excluded - so a reconciliation and a trip to the bank
    can never be looking at different money.
    """
    if tolerance_cents < 0:
        raise ValueError("the tolerance cannot be negative")
    slip = deposit_slip(database, on=on, method=method)
    recorded = int(slip["total_cents"])
    difference = int(statement_cents) - recorded
    return {
        "day": slip["day"],
        "method": slip["method"],
        "payments": slip["payments"],
        "recorded_cents": recorded,
        "statement_cents": int(statement_cents),
        "difference_cents": difference,
        "tolerance_cents": tolerance_cents,
        "matches": abs(difference) <= tolerance_cents,
        "items": slip["items"],
    }


def reconcile_all(
    database: Database,
    *,
    on: str,
    statement: dict[str, int] | None = None,
    tolerance_cents: int = 0,
) -> dict[str, Any]:
    """One day, every route: what the ledger says arrived, and the gap where a line was given.

    The month-end version of :func:`reconcile_day`. The bank statement is one page of lines,
    one per route, and reading them one command at a time is how a route gets skipped - so
    every route the ledger knows about is listed, with the routes the statement did not
    mention showing what the ledger recorded and no comparison.

    ``matches`` is true when every line that was given is inside the tolerance; a route the
    statement did not mention cannot fail the day, because nothing was claimed about it.
    """
    if tolerance_cents < 0:
        raise ValueError("the tolerance cannot be negative")
    given = statement or {}
    unknown = sorted(set(given) - set(PAYMENT_METHODS))
    if unknown:
        raise ValueError(f"unknown payment method: {', '.join(unknown)}")
    rows: list[dict[str, Any]] = []
    for method in PAYMENT_METHODS:
        slip = deposit_slip(database, on=on, method=method)
        recorded = int(slip["total_cents"])
        claimed = given.get(method)
        difference = None if claimed is None else int(claimed) - recorded
        rows.append(
            {
                "method": method,
                "payments": int(slip["payments"]),
                "recorded_cents": recorded,
                "statement_cents": claimed,
                "difference_cents": difference,
                "matches": None if difference is None else abs(difference) <= tolerance_cents,
            }
        )
    compared = [row for row in rows if row["matches"] is not None]
    return {
        "day": on,
        "routes": len(rows),
        "compared": len(compared),
        "recorded_cents": sum(int(row["recorded_cents"]) for row in rows),
        "difference_cents": sum(int(row["difference_cents"] or 0) for row in compared),
        "tolerance_cents": tolerance_cents,
        "matches": all(bool(row["matches"]) for row in compared),
        "items": rows,
    }
