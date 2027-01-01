"""How much of each client's credit limit is spoken for.

A credit limit is a decision the office made once and then stopped looking at: the client keeps
ordering, the balance keeps growing, and nobody notices the limit was passed three invoices ago.
This module reads the limit against what the client owes on the day asked about, so the answer to
"who is over their limit" is a list rather than a query somebody remembers to run.

Only open invoices count: a paid invoice is money that arrived, and a draft was never sent. A
client with no limit set is not measured against one - the report says so rather than pretending
the limit is zero.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.money_days import as_of
from specima.store.money_reports import open_invoices

NEAR_LIMIT_BP = 8_000


def credit_usage(database: Database, *, at: str) -> list[dict[str, Any]]:
    """Each client's limit, what it owes on the day, and how much of the limit that is."""
    moment = parse_date(at[:10]).isoformat()
    owed: dict[str, int] = {}
    for row in open_invoices(database, at=at):
        client_id = str(row["client_id"])
        owed[client_id] = owed.get(client_id, 0) + int(row["outstanding_cents"])
    rows: list[dict[str, Any]] = []
    for client in as_of(
        database, at, "SELECT id, code, name, credit_limit_cents FROM clients ORDER BY code", ()
    ):
        limit = client["credit_limit_cents"]
        outstanding = owed.get(str(client["id"]), 0)
        limit_cents = None if limit is None else int(str(limit))
        if limit_cents is None:
            state = "no limit"
            used = 0
        elif limit_cents == 0:
            state = "over" if outstanding > 0 else "clear"
            used = 10_000 if outstanding > 0 else 0
        else:
            used = outstanding * 10_000 // limit_cents
            if outstanding > limit_cents:
                state = "over"
            elif used >= NEAR_LIMIT_BP:
                state = "near"
            else:
                state = "clear"
        rows.append(
            {
                "client": str(client["code"]),
                "name": str(client["name"]),
                "limit_cents": "" if limit_cents is None else limit_cents,
                "outstanding_cents": outstanding,
                "used_bp": used,
                "state": state,
                "at": moment,
            }
        )
    return sorted(rows, key=lambda row: (-int(row["used_bp"]), str(row["client"])))
