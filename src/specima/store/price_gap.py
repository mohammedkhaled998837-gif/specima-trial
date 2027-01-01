"""What each account pays against the catalog, and how long that price has stood.

A negotiated price is the largest discount a laboratory gives, and it is the one nobody looks at
again: the catalog rises, the client's list does not, and the gap widens quietly for years. This
reads the list in force on a day against the catalog price of the same method-analyte pair, so the
office can see which accounts are buying below the book, by how much, and since when.

The gap is in basis points of the catalog price, negative when the client pays less, and it is
weighted by the catalog value of the list rather than by the count of lines: a discount on the one
expensive method matters more than the same percentage on a cheap one.
"""

from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code

GAP_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(*) AS items,
           sum(ma.price_cents) AS catalog_cents,
           sum(pli.price_cents) AS negotiated_cents,
           sum(CASE WHEN pli.price_cents < ma.price_cents THEN 1 ELSE 0 END) AS below_catalog,
           min(pl.effective_from) AS since
    FROM clients c
    JOIN price_lists pl
      ON pl.id = (SELECT p2.id FROM price_lists p2
                  WHERE p2.client_id = c.id
                    AND substr(p2.effective_from, 1, 10) <= ?
                    AND (p2.effective_to IS NULL OR substr(p2.effective_to, 1, 10) >= ?)
                  ORDER BY p2.effective_from DESC, p2.id DESC LIMIT 1)
    JOIN (SELECT item.price_list_id,item.method_analyte_id,
                 coalesce((SELECT json_extract(a.after_json,'$.price_cents')
                    FROM audit_entries a WHERE a.entity_id=item.price_list_id
                    AND a.action='price.set' AND substr(a.at,1,10)<=?
                    AND json_extract(a.after_json,'$.method_analyte_id')=item.method_analyte_id
                    ORDER BY a.at DESC,a.rowid DESC LIMIT 1),item.price_cents) AS price_cents
          FROM price_list_items item
          WHERE coalesce((SELECT min(substr(a.at,1,10)) FROM audit_entries a
                WHERE a.entity_id=item.price_list_id AND a.action='price.set'
                AND json_extract(a.after_json,'$.method_analyte_id')=item.method_analyte_id),
                '')<=?) pli ON pli.price_list_id = pl.id
    JOIN method_analytes ma ON ma.id = pli.method_analyte_id
    WHERE (? IS NULL OR c.id = ?)
    GROUP BY c.id
    ORDER BY (sum(pli.price_cents) - sum(ma.price_cents)) * 1.0 / max(sum(ma.price_cents), 1),
             c.code
"""


def price_gap(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client on one day: the list in force, its value against the catalog, and its age."""
    day = parse_date(at[:10])
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(
        GAP_SQL,
        (day.isoformat(), day.isoformat(), day.isoformat(), day.isoformat(), client_id, client_id),
    ):
        catalog = int(str(row["catalog_cents"] or 0))
        negotiated = int(str(row["negotiated_cents"] or 0))
        since = str(row["since"])[:10]
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "items": int(str(row["items"])),
                "catalog_cents": catalog,
                "negotiated_cents": negotiated,
                "gap_bp": 0 if catalog == 0 else (negotiated - catalog) * 10_000 // catalog,
                "below_catalog": int(str(row["below_catalog"] or 0)),
                "since": since,
                "days_in_force": _days_between(since, day),
            }
        )
    return rows


def _days_between(since: str, day: date) -> int:
    """Days from the price list's start to the report day, never negative."""
    started = parse_date(since)
    return max((day - started).days, 0)
