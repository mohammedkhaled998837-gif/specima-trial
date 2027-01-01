"""What a test costs.

Three prices can exist for the same analyte: the catalog price on the method, a
negotiated price on the client's price list, and the rush surcharge that applies
when the client wants the result inside the standard turnaround. Resolution is
by date. The price list in force on the supplied date wins, and
the catalog price is the fallback when the client has no list.

Money is integer cents throughout and the surcharge is rounded once, at the end,
so a rush test never costs a cent more than the arithmetic says.
"""

from datetime import date
from decimal import Decimal

from specima.errors import InputError, RuleViolation
from specima.money import apply_rate
from specima.records import record

MAX_RUSH_BP = 10_000
RUSH_HELP = f"Rush surcharge must be 0 to {MAX_RUSH_BP} whole basis points (5000 is 50%)."


def validate_rush_bp(bp: int) -> int:
    if isinstance(bp, bool) or not isinstance(bp, int) or not 0 <= bp <= MAX_RUSH_BP:
        raise InputError(RUSH_HELP, bp=repr(bp))
    return bp


@record
class PriceEntry:
    """One negotiated price, in force over a closed date range."""

    method_analyte_id: str
    price_cents: int
    rush_surcharge_bp: int = 0
    effective_from: date | None = None
    effective_to: date | None = None

    def __post_init__(self) -> None:
        if isinstance(self.price_cents, bool) or not isinstance(self.price_cents, int):
            raise InputError("price must be whole cents", price=repr(self.price_cents))
        if self.price_cents < 0:
            raise InputError("price must not be negative", price=self.price_cents)
        validate_rush_bp(self.rush_surcharge_bp)
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_to < self.effective_from
        ):
            raise InputError("price window ends before it starts")

    def covers(self, on_date: date) -> bool:
        if self.effective_from is not None and on_date < self.effective_from:
            return False
        return not (self.effective_to is not None and on_date > self.effective_to)


@record
class ResolvedPrice:
    """The price that applies to one ordered test."""

    price_cents: int
    rush_surcharge_bp: int
    source: str
    rush: bool = False

    @property
    def surcharge_cents(self) -> int:
        if not self.rush:
            return 0
        return apply_rate(self.price_cents, Decimal(self.rush_surcharge_bp) / Decimal(10000))

    @property
    def total_cents(self) -> int:
        return self.price_cents + self.surcharge_cents


def resolve_price(
    method_analyte_id: str,
    on_date: date,
    *,
    catalog_price_cents: int,
    entries: list[PriceEntry],
    rush: bool = False,
) -> ResolvedPrice:
    """Pick the negotiated price in force on ``on_date``, or the catalog price."""
    if not isinstance(on_date, date):
        raise InputError("a price needs the date it applies on")
    matching = [
        entry
        for entry in entries
        if entry.method_analyte_id == method_analyte_id and entry.covers(on_date)
    ]
    if len(matching) > 1:
        raise RuleViolation(
            "more than one price is in force for this test",
            method_analyte_id=method_analyte_id,
            on=on_date.isoformat(),
            count=len(matching),
        )
    if matching:
        chosen = matching[0]
        return ResolvedPrice(chosen.price_cents, chosen.rush_surcharge_bp, "price_list", rush)
    return ResolvedPrice(catalog_price_cents, 0, "catalog", rush)


def invoice_amount(quantity: int, unit_price_cents: int) -> int:
    """The amount for a line: a whole quantity at a unit price in cents."""
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise InputError("quantity must be a positive whole number", quantity=repr(quantity))
    if isinstance(unit_price_cents, bool) or not isinstance(unit_price_cents, int):
        raise InputError("unit price must be whole cents", price=repr(unit_price_cents))
    if unit_price_cents < 0:
        raise InputError("unit price must not be negative", price=unit_price_cents)
    return quantity * unit_price_cents
