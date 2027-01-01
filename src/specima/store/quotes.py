"""Quotations: what the laboratory offers, priced before any sample arrives.

A client asks what a suite of tests costs; the answer is a quote, not an
invoice. The difference matters: an invoice charges for work already released,
a quote promises a price for a window and can be declined or simply run out.

The price of each line is resolved by :func:`specima.domain.pricing.resolve_price`
on the quote's issue date, so the negotiated price list in force that day answers
first and the catalog price is the fallback - the same rule the invoice uses when
it prices a released test. The tax rate is the client's, applied once to the net.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from specima.clock import parse_date
from specima.domain.pricing import ResolvedPrice, resolve_price
from specima.errors import InputError, RuleViolation, require_found
from specima.money import apply_basis_points
from specima.store import quote_state
from specima.store.base import Repository
from specima.store.clients import require_client_allows
from specima.store.prices import catalog_prices, entries_for_client
from specima.store.quote_records import Quote, QuotedItem, QuoteLine
from specima.store.quote_writer import write_quote
from specima.store.testing import TestRepository

__all__ = ["Quote", "QuoteLine", "QuoteRepository", "QuotedItem"]

_SELECT = """
SELECT q.*, c.code AS client_code, c.name AS client_name
FROM quotes q
JOIN clients c ON c.id = q.client_id
"""


class QuoteRepository(Repository):
    """Quotes: priced offers that stand until a date or until answered."""

    @property
    def tests(self) -> TestRepository:
        """The ordered tests live in the testing aggregate; ask its repository."""
        return TestRepository(self.database)

    def create_quote(
        self,
        *,
        actor: str,
        client_id: str,
        issue_date: str,
        valid_until: str,
        items: Sequence[QuotedItem],
    ) -> Quote:
        """Price a basket for a client and record it as a draft quote."""
        client = require_client_allows(self.database, client_id=client_id, purpose="document")
        issued = parse_date(issue_date)
        valid = parse_date(valid_until)
        if valid < issued:
            raise InputError("a quote cannot expire before it is issued")
        if not items:
            raise RuleViolation("a quote needs at least one line", client_id=client_id)
        entries = entries_for_client(self.database, client_id)
        catalog = catalog_prices(self.database)
        priced: list[tuple[str, str, int, ResolvedPrice]] = []
        for item in items:
            known = catalog.get(item.method_analyte_id)
            if known is None:
                raise RuleViolation(
                    "this method-analyte is not in the catalog",
                    method_analyte_id=item.method_analyte_id,
                )
            description, catalog_cents = known
            resolved = resolve_price(
                item.method_analyte_id,
                issued,
                catalog_price_cents=catalog_cents,
                entries=entries,
            )
            priced.append((item.method_analyte_id, description, item.quantity, resolved))
        net = sum(quantity * resolved.price_cents for _, _, quantity, resolved in priced)
        tax = apply_basis_points(net, int(client["tax_rate_bp"]))
        quote_id, number = write_quote(
            self.database,
            client_id=client_id,
            tax_rate_bp=int(client["tax_rate_bp"]),
            issued=issued,
            valid_until=valid,
            net_cents=net,
            tax_cents=tax,
            lines=priced,
        )
        self.audit.record(
            actor=actor,
            action="quote.create",
            entity_type="quote",
            entity_id=quote_id,
            after={"number": number, "total_cents": net + tax},
        )
        return self.get_quote(quote_id)

    def get_quote(self, quote_id: str) -> Quote:
        """One quote with its lines, or a not-found error."""
        row = require_found(
            self.database.query_one(f"{_SELECT} WHERE q.id = ?", (quote_id,)),
            "no such quote",
            quote_id=quote_id,
        )
        return self._from_row(row)

    def quotes(self, *, client_id: str | None = None) -> list[Quote]:
        """Quotes, newest first, optionally narrowed to one client."""
        where, parameters = (
            ("", ()) if client_id is None else (" WHERE q.client_id = ?", (client_id,))
        )
        rows = self.database.query_all(
            f"{_SELECT}{where} ORDER BY q.issue_date DESC, q.number DESC",  # nosec B608
            parameters,
        )
        return [self._from_row(row) for row in rows]

    def order_quote(self, *, actor: str, quote_id: str, sample_id: str) -> list[str]:
        """Order the quoted tests on one sample, at the prices the quote promised.

        A quote the client accepted is what authorises the work, so the ordered
        tests carry the quote's own price rather than whatever the price list says
        today, and each one records the quote it came from. A line with a quantity
        above one is a promise for that many samples, and this orders one sample;
        the clerk orders the rest against the same quote.

        Each sample takes one place per available method-analyte. Repeated
        lines for the same test are used in position order. Cancelled orders
        still count, just as they do for a single place.

        Expiry is a status a periodic pass writes, so an accepted quote can sit past
        its own window while still reading as accepted. The window is compared here
        against the day the work is ordered, which is the day the price is claimed.
        """
        with self.database.transaction():
            return self._place_order(actor=actor, quote_id=quote_id, sample_id=sample_id)

    def _place_order(self, *, actor: str, quote_id: str, sample_id: str) -> list[str]:
        quote = self.get_quote(quote_id)
        if quote.status != "accepted":
            raise RuleViolation(
                "only an accepted quote can be ordered",
                quote_id=quote_id,
                status=quote.status,
            )
        today = self.database.now_text()[:10]
        if quote.valid_until < today:
            raise RuleViolation(
                "this quote has lapsed; the offer ran out before it was ordered",
                quote_id=quote_id,
                valid_until=quote.valid_until,
                ordered_on=today,
            )
        sample = require_found(
            self.database.query_one("SELECT * FROM samples WHERE id = ?", (sample_id,)),
            "no such sample",
            sample_id=sample_id,
        )
        if str(sample["client_id"]) != quote.client_id:
            raise RuleViolation(
                "this sample belongs to another client",
                quote_id=quote_id,
                sample_id=sample_id,
            )
        available: dict[str, QuoteLine] = {}
        for line in quote.lines:
            if line.remaining:
                available.setdefault(line.method_analyte_id, line)
        if not available:
            agreed = sum(line.quantity for line in quote.lines)
            ordered_count = sum(line.ordered for line in quote.lines)
            raise RuleViolation(
                f"All tests have already been ordered ({agreed} agreed, {ordered_count} ordered). "
                + ", ".join(
                    f"{line.description} {line.ordered}/{line.quantity}" for line in quote.lines
                ),
                quote_id=quote_id,
                agreed=agreed,
                ordered=ordered_count,
            )
        ordered: list[str] = []
        for line in available.values():
            test = self.tests.order_test(
                actor=actor,
                sample_id=sample_id,
                method_analyte_id=line.method_analyte_id,
                quote_id=quote_id,
                price_cents=line.unit_price_cents,
            )
            ordered.append(test.id)
        self.audit.record(
            actor=actor,
            action="quote.order",
            entity_type="quote",
            entity_id=quote_id,
            after={"sample_id": sample_id, "tests": ordered},
        )
        return ordered

    def send_quote(self, *, actor: str, quote_id: str) -> Quote:
        """Hand the offer to the client; it now stands until it expires."""
        return quote_state.send_quote(self, actor=actor, quote_id=quote_id)

    def accept_quote(self, *, actor: str, quote_id: str) -> Quote:
        """Record the client's acceptance of a sent quote."""
        return quote_state.accept_quote(self, actor=actor, quote_id=quote_id)

    def decline_quote(self, *, actor: str, quote_id: str, reason: str | None = None) -> Quote:
        """Record that the client turned the offer down."""
        return quote_state.decline_quote(self, actor=actor, quote_id=quote_id, reason=reason)

    def expire_quotes(self, *, actor: str, as_of: str) -> list[Quote]:
        """Close every sent quote whose window ended before ``as_of``."""
        return quote_state.expire_quotes(self, actor=actor, as_of=as_of)

    def _from_row(self, row: Any) -> Quote:
        lines = self.database.query_all(
            """
            WITH usage AS (
                SELECT method_analyte_id, count(*) AS used FROM sample_tests
                WHERE quote_id = ? GROUP BY method_analyte_id
            )
            SELECT l.*, min(quantity, max(0, coalesce(used, 0) + quantity -
                sum(quantity) OVER (PARTITION BY l.method_analyte_id ORDER BY position)
            )) AS ordered
            FROM quote_lines l LEFT JOIN usage USING (method_analyte_id)
            WHERE quote_id = ? ORDER BY position
            """,
            (row["id"], row["id"]),
        )
        return Quote(
            id=str(row["id"]),
            number=str(row["number"]),
            client_id=str(row["client_id"]),
            client_code=str(row["client_code"]),
            client_name=str(row["client_name"]),
            status=str(row["status"]),
            issue_date=str(row["issue_date"]),
            valid_until=str(row["valid_until"]),
            net_cents=int(row["net_cents"]),
            tax_rate_bp=int(row["tax_rate_bp"]),
            tax_cents=int(row["tax_cents"]),
            total_cents=int(row["total_cents"]),
            lines=tuple(
                QuoteLine(
                    method_analyte_id=str(line["method_analyte_id"]),
                    description=str(line["description"]),
                    quantity=int(line["quantity"]),
                    ordered=int(line["ordered"]),
                    unit_price_cents=int(line["unit_price_cents"]),
                    amount_cents=int(line["amount_cents"]),
                    price_source=str(line["price_source"]),
                )
                for line in lines
            ),
        )
