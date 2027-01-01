"""The records a quotation is made of.

Kept apart from the repository that writes them for the same reason the store is
split by aggregate: the file that answers "what is a quote" should not also hold
the queries that price one, and the p90 file size is a real signal.

`store/quotes.py` re-exports these names, so a caller keeps importing them from
the module that owns the aggregate.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.records import Record, record
from specima.store.validation import require_text


@record
class QuoteLine(Record):
    """One quoted test: a quantity of one method-analyte at one price."""

    method_analyte_id: str
    description: str
    quantity: int
    unit_price_cents: int
    amount_cents: int
    price_source: str
    ordered: int = 0

    @property
    def remaining(self) -> int:
        return self.quantity - self.ordered

    def as_dict(self) -> dict[str, Any]:
        return {**Record.as_dict(self), "remaining": self.remaining}


@record
class Quote(Record):
    """A priced offer to a client, with the window it stays open for."""

    id: str
    number: str
    client_id: str
    client_code: str
    client_name: str
    status: str
    issue_date: str
    valid_until: str
    net_cents: int
    tax_rate_bp: int
    tax_cents: int
    total_cents: int
    lines: tuple[QuoteLine, ...]

    def as_dict(self) -> dict[str, Any]:
        """The quote with its lines spelled out, for the JSON surface."""
        return {
            **Record.as_dict(self),
            "lines": [line.as_dict() for line in self.lines],
        }

    def is_open_on(self, on_date: date) -> bool:
        """Whether the offer still stands on a given day."""
        return self.status == "sent" and parse_date(self.valid_until) >= on_date


@record
class QuotedItem:
    """One thing to quote: a method-analyte and how many of it."""

    method_analyte_id: str
    quantity: int = 1

    def __post_init__(self) -> None:
        require_text(self.method_analyte_id, "method analyte")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise InputError("quantity must be a whole number", quantity=repr(self.quantity))
        if self.quantity <= 0:
            raise InputError("quantity must be positive", quantity=self.quantity)
