"""What a test costs, read out of the database.

Three callers need the same answer and must not answer it differently: ordering a
test (what this client pays), building a quote (what this client would pay), and an
invoice (what the ordered price says). The negotiated prices live in
``price_lists``/``price_list_items``; the catalog price lives on the
method-analyte. This module reads both into the shapes
:mod:`specima.domain.pricing` already speaks, so the resolution rule itself stays in
the domain and is written once.

`store/prices.py` re-exports these names, so a caller keeps importing them from the
module that owns the aggregate.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.domain.pricing import PriceEntry, ResolvedPrice, resolve_price
from specima.errors import NotFoundError


def entries_for_client(database: Any, client_id: str) -> list[PriceEntry]:
    """Every negotiated price this client has, in the shape the rule reads."""
    rows = database.query_all(
        """
        SELECT pli.method_analyte_id AS method_analyte_id,
               pli.price_cents AS price_cents,
               pli.rush_surcharge_bp AS rush_surcharge_bp,
               pl.name AS list_name,
               pl.effective_from AS effective_from,
               pl.effective_to AS effective_to
        FROM price_list_items pli
        JOIN price_lists pl ON pl.id = pli.price_list_id
        WHERE pl.client_id = ?
        """,
        (client_id,),
    )
    return [
        PriceEntry(
            method_analyte_id=str(row["method_analyte_id"]),
            price_cents=int(row["price_cents"]),
            rush_surcharge_bp=int(row["rush_surcharge_bp"]),
            effective_from=parse_date(str(row["effective_from"])),
            effective_to=(
                None if row["effective_to"] is None else parse_date(str(row["effective_to"]))
            ),
            list_name=str(row["list_name"]),
        )
        for row in rows
    ]


def catalog_prices(database: Any) -> dict[str, tuple[str, int]]:
    """Every method-analyte with the description a document line shows."""
    rows = database.query_all(
        """
        SELECT ma.id AS id, ma.price_cents AS price_cents,
               m.code AS method_code, a.code AS analyte_code, ma.unit AS unit
        FROM method_analytes ma
        JOIN methods m ON m.id = ma.method_id
        JOIN analytes a ON a.id = ma.analyte_id
        """
    )
    return {
        str(row["id"]): (
            f"{row['method_code']}/{row['analyte_code']} ({row['unit']})",
            int(row["price_cents"]),
        )
        for row in rows
    }


def price_for(
    database: Any,
    *,
    client_id: str,
    method_analyte_id: str,
    on_date: date,
    rush: bool = False,
) -> ResolvedPrice:
    """The price this client pays for one test on a given day."""
    row = database.query_one(
        "SELECT price_cents FROM method_analytes WHERE id = ?", (method_analyte_id,)
    )
    if row is None:
        raise NotFoundError("no such method analyte", method_analyte_id=method_analyte_id)
    return resolve_price(
        method_analyte_id,
        on_date,
        catalog_price_cents=int(row["price_cents"]),
        entries=entries_for_client(database, client_id),
        rush=rush,
    )
