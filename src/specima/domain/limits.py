"""Permit limits and the comparison a result has to pass.

A permit limit is not a bare number either: it has a unit, a basis (an upper
bound, a lower bound or a range), and it may be a limit on the value as reported
or on the value as measured. A non-detect result is compared as zero against a
maximum, which is the conservative reading a regulator expects; a result below a
minimum is an exceedance however it was qualified.
"""

from decimal import Decimal
from enum import Enum

from specima.domain.quantity import (
    Measurement,
    Qualifier,
    Unit,
    decimal_places,
    round_to_places,
)
from specima.errors import InputError, RuleViolation
from specima.records import record


class Compliance(str, Enum):
    """What a result says about the limit it is measured against."""

    PASS = "pass"
    EXCEED = "exceed"
    BELOW_MINIMUM = "below_minimum"
    INDETERMINATE = "indeterminate"

    @property
    def is_failure(self) -> bool:
        return self in {Compliance.EXCEED, Compliance.BELOW_MINIMUM}


@record
class Limit:
    """A permit limit: a ceiling, a floor, or a band."""

    comparison: str
    unit: Unit
    upper: Decimal | None = None
    lower: Decimal | None = None

    def __post_init__(self) -> None:
        if self.comparison not in {"max", "min", "range"}:
            raise InputError("unknown comparison", comparison=self.comparison)
        if self.comparison in {"max", "range"} and self.upper is None:
            raise InputError("this limit needs an upper value", comparison=self.comparison)
        if self.comparison in {"min", "range"} and self.lower is None:
            raise InputError("this limit needs a lower value", comparison=self.comparison)
        if self.lower is not None and self.upper is not None and self.lower > self.upper:
            raise InputError("limit band is inverted", lower=str(self.lower), upper=str(self.upper))


def evaluate(measurement: Measurement, limit: Limit) -> Compliance:
    """Compare a measurement against a permit limit.

    A non-detect is only evidence about a ceiling: ``<0.5`` against a maximum of
    ``1.0`` passes, and against a minimum of ``1.0`` it proves nothing, which is
    reported as indeterminate rather than guessed either way.
    """
    if measurement.qualifier is Qualifier.REJECTED:
        raise RuleViolation("a rejected result cannot be compared against a limit")
    upper, lower = _bounds(limit)
    converted = measurement.to_unit(limit.unit)
    if converted.qualifier is Qualifier.NON_DETECT:
        return _evaluate_non_detect(converted.value, limit.comparison, upper, lower)
    return _evaluate_value(converted.value, limit.comparison, upper, lower)


def _bounds(limit: Limit) -> tuple[Decimal | None, Decimal | None]:
    if limit.comparison == "max" and limit.upper is None:
        raise InputError("a ceiling needs an upper value")
    if limit.comparison == "min" and limit.lower is None:
        raise InputError("a floor needs a lower value")
    if limit.comparison == "range" and (limit.upper is None or limit.lower is None):
        raise InputError("a band needs both bounds")
    return limit.upper, limit.lower


def _evaluate_non_detect(
    value: Decimal, comparison: str, upper: Decimal | None, _lower: Decimal | None
) -> Compliance:
    """A non-detect at a detection limit, read against a limit.

    ``<2.0`` against a ceiling of ``1.0`` is not an exceedance: nothing above the
    detection limit was seen, and the method simply could not look below it. It is
    not compliance either. Reporting it as an exceedance would accuse the client
    of a violation the evidence does not support, so the answer is indeterminate
    and the bench has to run the test at a lower detection limit.
    """
    if comparison == "max":
        assert upper is not None
        return Compliance.PASS if value <= upper else Compliance.INDETERMINATE
    if comparison == "min":
        return Compliance.INDETERMINATE
    return Compliance.INDETERMINATE


def _evaluate_value(
    value: Decimal, comparison: str, upper: Decimal | None, lower: Decimal | None
) -> Compliance:
    if comparison == "max":
        assert upper is not None
        return Compliance.PASS if value <= upper else Compliance.EXCEED
    if comparison == "min":
        assert lower is not None
        return Compliance.PASS if value >= lower else Compliance.BELOW_MINIMUM
    assert upper is not None
    assert lower is not None
    if value > upper:
        return Compliance.EXCEED
    if value < lower:
        return Compliance.BELOW_MINIMUM
    return Compliance.PASS


def format_for_report(measurement: Measurement, *, places: int | None = None) -> str:
    """Render a measurement at the reporting precision of its limit."""
    if places is None:
        places = decimal_places(measurement.detection_limit or measurement.value)
    value = round_to_places(measurement.value, places)
    if measurement.qualifier is Qualifier.NON_DETECT:
        return f"<{value}"
    return str(value)
