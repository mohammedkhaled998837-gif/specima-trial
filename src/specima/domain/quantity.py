"""Measured values.

A laboratory result is not a number. It is a number, a unit, a reporting
precision and a qualifier: "below the detection limit" is written ``<0.5``, not
``0``; a value read off a diluted aliquot is multiplied back before it is
reported; a value that a permit limit has to be compared against must be in the
same unit as the limit.

This module keeps those four things together so that no code path can compare a
bare float against a limit and quietly get the wrong answer. Values are
:class:`decimal.Decimal`, never ``float``: 0.1 + 0.2 must be 0.3 in a report that
goes to a regulator.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum

from specima.errors import InputError
from specima.records import record

VALUE_PATTERN = re.compile(r"^-?\d+(?:\.\d+)?$")
MAX_SIGNIFICANT_DIGITS = 15


class Qualifier(str, Enum):
    """How a reported value relates to what the instrument could see."""

    NONE = "none"
    NON_DETECT = "non_detect"
    ESTIMATED = "estimated"
    REJECTED = "rejected"

    @property
    def is_usable(self) -> bool:
        """True when the value may be compared against a limit."""
        return self in {Qualifier.NONE, Qualifier.NON_DETECT, Qualifier.ESTIMATED}


@record
class Unit:
    """A unit of concentration, with the dimension it belongs to."""

    symbol: str
    dimension: str
    to_base: Decimal

    def convert_to(self, other: Unit) -> Decimal:
        """The factor that turns a value in this unit into one in ``other``."""
        if self.dimension != other.dimension:
            raise InputError(
                "units measure different things",
                left=self.symbol,
                right=other.symbol,
                dimensions=[self.dimension, other.dimension],
            )
        return self.to_base / other.to_base


MASS_PER_VOLUME = "mass_per_volume"
MASS_PER_MASS = "mass_per_mass"
UNITS: dict[str, Unit] = {
    "g/L": Unit("g/L", MASS_PER_VOLUME, Decimal(1000)),
    "mg/L": Unit("mg/L", MASS_PER_VOLUME, Decimal(1)),
    "ug/L": Unit("ug/L", MASS_PER_VOLUME, Decimal("0.001")),
    "ng/L": Unit("ng/L", MASS_PER_VOLUME, Decimal("0.000001")),
    "g/kg": Unit("g/kg", MASS_PER_MASS, Decimal(1000)),
    "mg/kg": Unit("mg/kg", MASS_PER_MASS, Decimal(1)),
    "ug/kg": Unit("ug/kg", MASS_PER_MASS, Decimal("0.001")),
}


def unit_from_text(text: str) -> Unit:
    """Look up a unit by its symbol."""
    if not isinstance(text, str):
        raise InputError("unit must be text", value=repr(text))
    key = text.strip()
    try:
        return UNITS[key]
    except KeyError as exc:
        raise InputError("unknown unit", unit=key, known=sorted(UNITS)) from exc


def parse_decimal(text: str) -> Decimal:
    """Parse a plain decimal, refusing exponents, grouping and junk."""
    if not isinstance(text, str):
        raise InputError("value must be text", value=repr(text))
    candidate = text.strip()
    if not candidate:
        raise InputError("value is empty")
    if not VALUE_PATTERN.match(candidate):
        raise InputError("value must be a plain decimal", value=candidate)
    if len(candidate.replace("-", "").replace(".", "").lstrip("0")) > MAX_SIGNIFICANT_DIGITS:
        raise InputError("value carries more significant digits than a result can", value=candidate)
    try:
        return Decimal(candidate)
    except InvalidOperation as exc:  # pragma: no cover - the pattern already rejects this
        raise InputError("value is not a number", value=candidate) from exc


def plain(value: Decimal) -> str:
    """Render a decimal without an exponent, so ``5E+2`` reads as ``500``."""
    return format(value, "f")


def decimal_places(value: Decimal) -> int:
    """How many decimal places a value is written with."""
    exponent = value.as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


def round_to_places(value: Decimal, places: int) -> Decimal:
    """Round half up to a number of decimal places."""
    if places < 0:
        raise InputError("decimal places must not be negative", places=places)
    quantum = Decimal(1).scaleb(-places)
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


@record
class Measurement:
    """A reported value with its unit and qualifier.

    ``value`` is what goes in the report. For a non-detect that is the
    detection limit the instrument could not see past, which is why the
    qualifier has to travel with the number.
    """

    value: Decimal
    unit: Unit
    qualifier: Qualifier = Qualifier.NONE
    detection_limit: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.value, Decimal):
            raise InputError("a measurement value must be a Decimal", value=repr(self.value))
        if self.value < 0:
            raise InputError("a measurement value must not be negative", value=str(self.value))
        if self.detection_limit is not None:
            if self.detection_limit < 0:
                raise InputError(
                    "a detection limit must not be negative", limit=str(self.detection_limit)
                )
            if self.qualifier is Qualifier.NON_DETECT and self.value != self.detection_limit:
                raise InputError(
                    "a non-detect is reported at the detection limit",
                    value=str(self.value),
                    limit=str(self.detection_limit),
                )
            if self.qualifier is not Qualifier.NON_DETECT and self.value < self.detection_limit:
                raise InputError(
                    "a value below the detection limit must be qualified as a non-detect",
                    value=str(self.value),
                    limit=str(self.detection_limit),
                )

    def __str__(self) -> str:
        if self.qualifier is Qualifier.NON_DETECT:
            return f"<{plain(self.value)} {self.unit.symbol}"
        suffix = ""
        if self.qualifier is Qualifier.ESTIMATED:
            suffix = " J"
        elif self.qualifier is Qualifier.REJECTED:
            suffix = " R"
        return f"{plain(self.value)} {self.unit.symbol}{suffix}"

    def to_unit(self, target: Unit) -> Measurement:
        """Re-express the measurement in another unit of the same dimension.

        The result keeps the decimal places it was written with, so ``<0.5 mg/L``
        becomes ``<500.0 ug/L`` rather than an exponent form that a report
        reader has to decode.
        """
        factor = self.unit.convert_to(target)
        limit = None if self.detection_limit is None else self.detection_limit * factor
        return Measurement(self.value * factor, target, self.qualifier, limit)

    def as_dict(self) -> dict[str, str]:
        return {
            "value": plain(self.value),
            "unit": self.unit.symbol,
            "qualifier": self.qualifier.value,
            "text": str(self),
        }


def parse_measurement(text: str, *, unit: str, detection_limit: str | None = None) -> Measurement:
    """Parse a reported value such as ``"12.5"`` or ``"<0.5"``."""
    if not isinstance(text, str):
        raise InputError("measurement must be text", value=repr(text))
    candidate = text.strip()
    qualifier = Qualifier.NONE
    if candidate.startswith("<"):
        qualifier = Qualifier.NON_DETECT
        candidate = candidate[1:].strip()
    elif candidate.endswith("J"):
        qualifier = Qualifier.ESTIMATED
        candidate = candidate[:-1].strip()
    elif candidate.endswith("R"):
        qualifier = Qualifier.REJECTED
        candidate = candidate[:-1].strip()
    value = parse_decimal(candidate)
    limit = None if detection_limit is None else parse_decimal(detection_limit)
    if qualifier is Qualifier.NON_DETECT and limit is None:
        raise InputError(
            "a non-detect needs the detection limit it was measured against", value=text
        )
    return Measurement(value, unit_from_text(unit), qualifier, limit)


def from_instrument(
    raw: Decimal, dilution: int, *, unit: Unit, detection_limit: Decimal
) -> Measurement:
    """Turn a raw instrument reading on a diluted aliquot into a reported value."""
    if isinstance(dilution, bool) or not isinstance(dilution, int) or dilution < 1:
        raise InputError("dilution factor must be a whole number of one or more", dilution=dilution)
    if raw < 0:
        raise InputError("an instrument reading must not be negative", raw=str(raw))
    reported = raw * dilution
    limit = detection_limit * dilution
    qualifier = Qualifier.NON_DETECT if reported < limit else Qualifier.NONE
    value = limit if qualifier is Qualifier.NON_DETECT else reported
    return Measurement(value, unit, qualifier, limit)
