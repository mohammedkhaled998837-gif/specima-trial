"""Exact money arithmetic.

Every amount in Hirebound is an integer number of US cents. Amounts arrive as
text from the CLI and from imports, are parsed once at the boundary, and are
never represented as floats. A value with more precision than a cent (``"10.005"``)
is refused rather than rounded: a hire business that silently rounds money is
losing somebody's money.

One helper exists because splitting money is where cents go missing: :func:`allocate`
divides an amount in proportion to integer weights using the largest-remainder
method, so the parts always add back to the total. An equal split is a weighted one
with equal weights, and it is the only split the product asks for.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from specima.errors import InputError, MoneyError
from specima.records import record

CURRENCY_USD = "USD"
CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
AMOUNT_PATTERN = re.compile(r"^-?\d+(?:\.\d{1,2})?$")
MAX_CENTS = 10**15
_CENT = Decimal("0.01")


def parse_cents(text: str) -> int:
    """Parse a decimal amount such as ``"1234.56"`` into integer cents.

    Accepts an optional minus sign and at most two decimal places. Grouping
    separators, exponents, currency symbols and trailing text are refused, as
    is any amount with more precision than one cent.
    """
    if not isinstance(text, str):
        raise InputError("amount must be text", value=repr(text))
    candidate = text.strip()
    if not candidate:
        raise MoneyError("amount is empty")
    if not AMOUNT_PATTERN.match(candidate):
        if re.match(r"^-?\d+\.\d{3,}$", candidate):
            raise MoneyError("amount has more precision than a cent", value=candidate)
        raise MoneyError(
            "amount must be a plain decimal with at most two decimal places", value=candidate
        )
    try:
        amount = Decimal(candidate)
    except InvalidOperation as exc:  # pragma: no cover - regex already rejects this
        raise MoneyError("amount is not a number", value=candidate) from exc
    cents = int((amount * 100).to_integral_value(rounding=ROUND_HALF_UP))
    if abs(cents) > MAX_CENTS:
        raise MoneyError("amount is outside the supported range", value=candidate)
    return cents


def format_cents(cents: int, *, currency: str = CURRENCY_USD) -> str:
    """Render cents for people: ``-123456`` becomes ``-$1,234.56``."""
    _require_int(cents)
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), 100)
    return (
        f"{sign}${whole:,}.{part:02d}"
        if currency == CURRENCY_USD
        else (f"{sign}{whole:,}.{part:02d} {currency}")
    )


def format_cents_plain(cents: int) -> str:
    """Render cents for machines and CSV: ``-123456`` becomes ``-1234.56``."""
    _require_int(cents)
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), 100)
    return f"{sign}{whole}.{part:02d}"


def apply_rate(cents: int, rate: Decimal | str | int) -> int:
    """Multiply an amount by a rate and round half up to whole cents.

    Used for tax, damage waivers and percentage discounts, where the rate is a
    decimal fraction (``Decimal("0.0825")`` for 8.25%).
    """
    _require_int(cents)
    decimal_rate = _as_decimal(rate)
    if decimal_rate < 0:
        raise MoneyError("rate must not be negative", rate=str(rate))
    return int((Decimal(cents) * decimal_rate).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent_of(cents: int, percent: Decimal | str | int) -> int:
    """Multiply by a percentage written as a percentage (``8.25`` for 8.25%)."""
    return apply_rate(cents, _as_decimal(percent) / Decimal(100))


def apply_basis_points(cents: int, basis_points: int) -> int:
    """Multiply an amount by a rate written in basis points (``500`` for 5%).

    Basis points are how the tax rate and the rush surcharge are stored: whole
    hundredths of a percent, so no rate is ever held as a float.
    """
    _require_int(cents)
    return apply_rate(cents, Decimal(basis_points) / Decimal(10000))


def allocate(total_cents: int, weights: Sequence[int]) -> list[int]:
    """Split an amount in proportion to integer weights, largest remainder first."""
    _require_int(total_cents)
    if not weights:
        raise InputError("allocate needs at least one weight")
    for weight in weights:
        if isinstance(weight, bool) or not isinstance(weight, int):
            raise InputError("weights must be whole numbers", weight=repr(weight))
        if weight < 0:
            raise InputError("weights must not be negative", weight=weight)
    total_weight = sum(weights)
    if total_weight == 0:
        raise InputError("at least one weight must be positive", weights=list(weights))
    sign = -1 if total_cents < 0 else 1
    magnitude = abs(total_cents)
    shares = [magnitude * weight // total_weight for weight in weights]
    remainders = [magnitude * weight % total_weight for weight in weights]
    leftover = magnitude - sum(shares)
    order = sorted(range(len(weights)), key=lambda index: (-remainders[index], index))
    for index in order[:leftover]:
        shares[index] += 1
    return [sign * share for share in shares]


def sum_cents(values: Iterable[int]) -> int:
    """Total a series of amounts, refusing anything that is not an int."""
    total = 0
    for value in values:
        _require_int(value)
        total += value
    return total


def _as_decimal(rate: Decimal | str | int) -> Decimal:
    if isinstance(rate, Decimal):
        return rate
    if isinstance(rate, bool):
        raise MoneyError("rate must be a number", rate=repr(rate))
    if isinstance(rate, int):
        return Decimal(rate)
    if isinstance(rate, str):
        try:
            return Decimal(rate.strip())
        except InvalidOperation as exc:
            raise MoneyError("rate is not a number", rate=rate) from exc
    raise MoneyError("rate must be a Decimal, int or string", rate=repr(rate))


def _require_int(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise MoneyError("amount must be whole cents", value=repr(value))


@record
class Money:
    """An amount in cents together with its currency."""

    cents: int
    currency: str = CURRENCY_USD

    def __post_init__(self) -> None:
        _require_int(self.cents)
        if not CURRENCY_PATTERN.match(self.currency):
            raise MoneyError("currency must be a three-letter code", currency=self.currency)
        if abs(self.cents) > MAX_CENTS:
            raise MoneyError("amount is outside the supported range", value=self.cents)

    def __add__(self, other: Money) -> Money:
        return self._combine(other, 1)

    def __sub__(self, other: Money) -> Money:
        return self + (-other)

    def _combine(self, other: Money, sign: int) -> Money:
        """Add or subtract another amount in the same currency, by one rule.

        Adding and subtracting differ only in the sign of the second operand, and both have to
        refuse a mixed currency the same way, so the check and the arithmetic live here once.
        """
        self._require_same_currency(other)
        return Money(self.cents + sign * other.cents, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.cents, self.currency)

    def times(self, quantity: int) -> Money:
        _require_int(quantity)
        return Money(self.cents * quantity, self.currency)

    def with_rate(self, rate: Decimal | str | int) -> Money:
        return Money(apply_rate(self.cents, rate), self.currency)

    def to_dict(self) -> dict[str, object]:
        return {"cents": self.cents, "currency": self.currency, "text": self.text}

    @property
    def text(self) -> str:
        return format_cents(self.cents, currency=self.currency)

    def _require_same_currency(self, other: Money) -> None:
        if not isinstance(other, Money):
            raise MoneyError("can only combine money with money", other=repr(other))
        if other.currency != self.currency:
            raise MoneyError(
                "cannot combine different currencies",
                left=self.currency,
                right=other.currency,
            )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Money({self.cents}, {self.currency!r})"
