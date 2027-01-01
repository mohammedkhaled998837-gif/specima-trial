"""What a test costs, read from the database in one place.

Three callers need the same answer and must not answer it differently: ordering a
test (what this client pays), building a quote (what this client would pay), and
an invoice (what the ordered price says). The negotiated prices live in
``price_lists``/``price_list_items``; the catalog price lives on the
method-analyte. This module reads both into the shapes
:mod:`specima.domain.pricing` already speaks, so the resolution rule itself stays
in the domain and is written once.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.domain.pricing import overlap_message, overlapping, validate_rush_bp
from specima.errors import InputError, NotFoundError, RuleViolation, require_found
from specima.ids import new_id
from specima.money import apply_basis_points
from specima.records import Record, record
from specima.store.base import Repository
from specima.store.price_lookup import (
    catalog_prices,
    entries_for_client,
    price_for,
)
from specima.store.validation import require_int_in_range, require_text

__all__ = [
    "PriceListItem",
    "PriceRepository",
    "catalog_prices",
    "entries_for_client",
    "price_for",
]


@record
class PriceListItem(Record):
    """One negotiated price as an operator reads it back."""

    client_code: str
    list_name: str
    effective_from: str
    effective_to: str | None
    method_code: str
    analyte_code: str
    price_cents: int
    rush_surcharge_bp: int


class PriceRepository(Repository):
    """The negotiated prices a client has agreed to, by window."""

    def set_price(
        self,
        *,
        actor: str,
        client_id: str,
        list_name: str,
        effective_from: str,
        effective_to: str | None,
        method_analyte_id: str,
        price_cents: int,
        rush_surcharge_bp: int = 0,
    ) -> PriceListItem:
        """Put one negotiated price in force, creating the list when it is new.

        Four steps, each of which used to be a block in this one method: read what
        is being priced, check the window, put the list in force, put the item in
        it. The order matters - a list is created before the item that belongs to
        it - and the audit entry is written once, after both.
        """
        client = require_found(
            self.database.query_one("SELECT * FROM clients WHERE id = ?", (client_id,)),
            "no such client",
            client_id=client_id,
        )
        codes = self._codes_for(method_analyte_id)
        clean_name = require_text(list_name, "price list name")
        start, end = _window(effective_from, effective_to)
        clean_price = require_int_in_range(
            price_cents, "price in cents", minimum=0, maximum=100_000_000
        )
        clean_bp = validate_rush_bp(rush_surcharge_bp)
        list_id = self._list_in_force(client_id=client_id, name=clean_name, start=start, end=end)
        self._item_in_force(
            list_id=list_id,
            method_analyte_id=method_analyte_id,
            price_cents=clean_price,
            rush_surcharge_bp=clean_bp,
        )
        self.audit.record(
            actor=actor,
            action="price.set",
            entity_type="price_list",
            entity_id=list_id,
            after={
                "client_code": str(client["code"]),
                "name": clean_name,
                "method_analyte_id": method_analyte_id,
                "price_cents": clean_price,
                "rush_surcharge_bp": clean_bp,
            },
        )
        return PriceListItem(
            client_code=str(client["code"]),
            list_name=clean_name,
            effective_from=start.isoformat(),
            effective_to=None if end is None else end.isoformat(),
            method_code=str(codes["method_code"]),
            analyte_code=str(codes["analyte_code"]),
            price_cents=clean_price,
            rush_surcharge_bp=clean_bp,
        )

    def overlap_warning(
        self, *, client_id: str, method_analyte_id: str, price: PriceListItem
    ) -> str | None:
        """What to do when another list prices the same test on a day this price covers."""
        start, end = _window(price.effective_from, price.effective_to)
        together = overlapping(
            [
                entry
                for entry in entries_for_client(self.database, client_id)
                if entry.method_analyte_id == method_analyte_id
            ],
            start,
            end,
        )
        if len(together) < 2:
            return None
        first = max(start, *(entry.effective_from or start for entry in together))
        return "Saved, but " + overlap_message(first, overlapping(together, first, first))

    def _codes_for(self, method_analyte_id: str) -> dict[str, Any]:
        """The method and analyte codes of the pair being priced."""
        codes = self.database.query_one(
            """
            SELECT m.code AS method_code, a.code AS analyte_code
            FROM method_analytes ma
            JOIN methods m ON m.id = ma.method_id
            JOIN analytes a ON a.id = ma.analyte_id
            WHERE ma.id = ?
            """,
            (method_analyte_id,),
        )
        if codes is None:
            raise NotFoundError("no such method analyte", method_analyte_id=method_analyte_id)
        return dict(codes)

    def _list_in_force(self, *, client_id: str, name: str, start: date, end: date | None) -> str:
        """The client's list for this name and start date, created when it is new.

        A list is identified by the day it starts: agreeing a second price on the
        same day extends the list that is already there rather than making a
        second one with the same name and window.
        """
        row = self.database.query_one(
            "SELECT id FROM price_lists WHERE client_id = ? AND name = ? AND effective_from = ?",
            (client_id, name, start.isoformat()),
        )
        end_text = None if end is None else end.isoformat()
        if row is not None:
            list_id = str(row["id"])
            self.database.execute(
                "UPDATE price_lists SET effective_to = ? WHERE id = ?", (end_text, list_id)
            )
            return list_id
        list_id = new_id("prl", clock=self.database.clock)
        self.database.execute(
            """
            INSERT INTO price_lists (id, client_id, name, effective_from, effective_to, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (list_id, client_id, name, start.isoformat(), end_text, self.database.now_text()),
        )
        return list_id

    def _item_in_force(
        self, *, list_id: str, method_analyte_id: str, price_cents: int, rush_surcharge_bp: int
    ) -> None:
        """The price for one pair on one list, replacing an earlier one for the same pair."""
        existing = self.database.query_one(
            "SELECT id FROM price_list_items WHERE price_list_id = ? AND method_analyte_id = ?",
            (list_id, method_analyte_id),
        )
        if existing is not None:
            self.database.execute(
                "UPDATE price_list_items SET price_cents = ?, rush_surcharge_bp = ? WHERE id = ?",
                (price_cents, rush_surcharge_bp, str(existing["id"])),
            )
            return
        self.database.execute(
            """
            INSERT INTO price_list_items (
                id, price_list_id, method_analyte_id, price_cents, rush_surcharge_bp
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                new_id("pli", clock=self.database.clock),
                list_id,
                method_analyte_id,
                price_cents,
                rush_surcharge_bp,
            ),
        )

    def copy_prices(
        self,
        *,
        actor: str,
        from_client_id: str,
        to_client_id: str,
        list_name: str,
        effective_from: str,
        effective_to: str | None,
        uplift_bp: int = 0,
    ) -> list[PriceListItem]:
        """Give one client the prices another client already agreed to, with an optional uplift.

        Two accounts on the same agreement is the ordinary case - a group buying for three sites, a
        new company formed out of an old one - and retyping forty prices is how a typo enters a
        price list that nobody checks again. The source is the list the other client had in force on
        the day the new list starts, so a copy taken in January does not pick up a December list.

        The uplift is in basis points and is applied per line, rounded to the cent, so a five per
        cent rise is the same five per cent on a 12.00 test as on a 400.00 one.
        """
        if from_client_id == to_client_id:
            raise InputError("a price list cannot be copied onto the client that holds it")
        clean_uplift = require_int_in_range(
            uplift_bp, "uplift in basis points", minimum=-5_000, maximum=10_000
        )
        start, end = _window(effective_from, effective_to)
        source = self._source_list(from_client_id=from_client_id, start=start)
        items = self.database.query_all(
            """
            SELECT method_analyte_id, price_cents, rush_surcharge_bp
            FROM price_list_items WHERE price_list_id = ? ORDER BY method_analyte_id
            """,
            (source,),
        )
        if not items:
            raise NotFoundError(
                "the client being copied has no negotiated prices", price_list_id=source
            )
        copied: list[PriceListItem] = []
        for item in items:
            base = int(str(item["price_cents"]))
            copied.append(
                self.set_price(
                    actor=actor,
                    client_id=to_client_id,
                    list_name=list_name,
                    effective_from=start.isoformat(),
                    effective_to=None if end is None else end.isoformat(),
                    method_analyte_id=str(item["method_analyte_id"]),
                    price_cents=base + apply_basis_points(base, clean_uplift),
                    rush_surcharge_bp=int(str(item["rush_surcharge_bp"])),
                )
            )
        return copied

    def _source_list(self, *, from_client_id: str, start: date) -> str:
        """The other client's list to copy from: the one in force on the day, or the latest one."""
        row = self.database.query_one(
            """
            SELECT id FROM price_lists
            WHERE client_id = ? AND substr(effective_from, 1, 10) <= ?
            ORDER BY effective_from DESC, id DESC LIMIT 1
            """,
            (from_client_id, start.isoformat()),
        )
        if row is None:
            raise NotFoundError("no price list to copy from", client_id=from_client_id)
        return str(row["id"])

    def prices(self, *, client_id: str) -> list[PriceListItem]:
        """Every negotiated price this client has, oldest window first."""
        rows = self.database.query_all(
            """
            SELECT c.code AS client_code, pl.name AS list_name,
                   pl.effective_from AS effective_from, pl.effective_to AS effective_to,
                   m.code AS method_code, a.code AS analyte_code,
                   pli.price_cents AS price_cents, pli.rush_surcharge_bp AS rush_surcharge_bp
            FROM price_list_items pli
            JOIN price_lists pl ON pl.id = pli.price_list_id
            JOIN clients c ON c.id = pl.client_id
            JOIN method_analytes ma ON ma.id = pli.method_analyte_id
            JOIN methods m ON m.id = ma.method_id
            JOIN analytes a ON a.id = ma.analyte_id
            WHERE pl.client_id = ?
            ORDER BY pl.effective_from, m.code, a.code
            """,
            (client_id,),
        )
        return [
            PriceListItem(
                client_code=str(row["client_code"]),
                list_name=str(row["list_name"]),
                effective_from=str(row["effective_from"]),
                effective_to=(None if row["effective_to"] is None else str(row["effective_to"])),
                method_code=str(row["method_code"]),
                analyte_code=str(row["analyte_code"]),
                price_cents=int(row["price_cents"]),
                rush_surcharge_bp=int(row["rush_surcharge_bp"]),
            )
            for row in rows
        ]


def _window(effective_from: str, effective_to: str | None) -> tuple[date, date | None]:
    """Read a price window and refuse one that ends before it starts."""
    start = parse_date(effective_from)
    end = None if effective_to is None else parse_date(effective_to)
    if end is not None and end < start:
        raise RuleViolation(
            "a price list ends before it starts",
            effective_from=start.isoformat(),
            effective_to=end.isoformat(),
        )
    return start, end
