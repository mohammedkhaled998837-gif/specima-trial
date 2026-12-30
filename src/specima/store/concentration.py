"""How much of the work comes from how few clients.

A laboratory with one client at forty percent of its revenue is a laboratory that cannot afford
to lose an argument with that client, and nothing in a revenue report says so - the total looks
healthy right up to the month the client leaves. This module reads the per-client revenue of a
window and turns it into a share of the whole, with the running total that shows how few
accounts carry the book.

The shares are in basis points, like every other rate in this repository, and they are worked
out from the same figures the revenue report prints, so the two cannot disagree about what a
client was invoiced.
"""

from typing import Any

from specima.errors import InputError
from specima.store.base import Database
from specima.store.revenue_reports import revenue_by_client


def client_concentration(
    database: Database, *, since: str, until: str, top: int | None = None
) -> list[dict[str, Any]]:
    """Each client's share of what was invoiced in the window, largest first.

    ``top`` narrows the answer to the first accounts - the ones a decision is about - and the
    shares are still shares of the whole window, not of the shortened list: a top three that
    added up to a hundred percent would say nothing.
    """
    if top is not None and top < 1:
        raise InputError("the top must be at least one", value=top)
    rows = sorted(
        revenue_by_client(database, since=since, until=until),
        key=lambda row: (-int(row["total_cents"]), str(row["client"])),
    )
    total = sum(int(row["total_cents"]) for row in rows)
    shares: list[dict[str, Any]] = []
    running = 0
    for row in rows:
        share = 0 if total == 0 else int(row["total_cents"]) * 10_000 // total
        running += share
        shares.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "invoices": int(row["invoices"]),
                "total_cents": int(row["total_cents"]),
                "share_bp": share,
                "cumulative_bp": running,
            }
        )
    return shares if top is None else shares[:top]
