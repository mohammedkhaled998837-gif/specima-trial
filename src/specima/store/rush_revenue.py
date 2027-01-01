"""The net rush premium per client and month, included in billed test prices."""

from typing import Any

from specima.store.base import Database
from specima.store.reports import scope_and_rows
from specima.store.rush_postings import rush_postings


def rush_revenue(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and month: the ordinary billing, the rush premium, and the premium's share."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    totals: dict[tuple[str, str, str], tuple[int, int]] = {}
    for row, premium in rush_postings(database, start, end, client_id):
        key = (row["client"], row["name"], row["day"][:7])
        billed, rush = totals.get(key, (0, 0))
        totals[key] = billed + row["amount"], rush + premium
    for (client, name, month), (billed, rush) in totals.items():
        rows.append(
            {
                "client": client,
                "name": name,
                "month": month,
                "base_cents": billed - rush,
                "rush_cents": rush,
                "billed_cents": billed,
                "rush_bp": 0 if billed == 0 else rush * 10_000 // billed,
            }
        )
    return sorted(rows, key=lambda r: (r["month"], -r["rush_cents"], r["client"]))
