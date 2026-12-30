"""How long a client's unapplied money would carry them.

A client holding credit is not a client who owes nothing: the money is already ours and no invoice
has claimed it, and the question the office asks next is how far it goes. A thousand pounds of
credit against a client who bills twenty thousand a quarter is a rounding error; the same thousand
against a client who bills nothing at all is money that will sit there until somebody refunds it.

The cover is measured against the client's own recent billing, read over a trailing window ending on
the day of the report, so a client who has stopped sending work shows as uncovered rather than as
well funded. The answer is in whole days, and it is absent - not zero - for a client with credit and
no billing in the window, because there is nothing to divide by and calling it zero would read as
"the money is spent".
"""

from datetime import timedelta
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_reports import client_credit
from specima.store.revenue_reports import revenue_by_client


def credit_cover(
    database: Database, *, at: str, days: int = 90, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client holding credit: the money, the billing behind it, and the days it covers."""
    if isinstance(days, bool) or not isinstance(days, int):
        raise InputError("the trailing window must be whole days", days=days)
    if days <= 0:
        raise InputError("the trailing window must be positive", days=days)
    moment = parse_date(at)
    start = (moment - timedelta(days=days - 1)).isoformat()
    end = moment.isoformat()
    billed: dict[str, int] = {}
    for row in revenue_by_client(database, since=f"{start}T00:00:00Z", until=f"{end}T23:59:59Z"):
        billed[str(row["client"])] = int(row["total_cents"])
    wanted = None if client_code is None else client_code
    if wanted is not None:
        client_id_by_code(database, wanted)
    rows: list[dict[str, Any]] = []
    for row in client_credit(database, at=at):
        client = str(row["client"])
        if wanted is not None and client != wanted:
            continue
        credit = int(row["credit_cents"])
        invoiced = billed.get(client, 0)
        entry: dict[str, Any] = {
            "client": client,
            "name": row["name"],
            "credit_cents": credit,
            "billed_cents": invoiced,
            "window_days": days,
        }
        if invoiced > 0:
            entry["cover_days"] = credit * days // invoiced
        rows.append(entry)
    rows.sort(key=lambda item: (-int(item["credit_cents"]), str(item["client"])))
    return rows
