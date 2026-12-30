"""The records a result is made of.

Kept apart from the repository that writes them for the same reason the store is
split by aggregate: the file that answers "what is a result" should not also hold
the gates that release one, and the p90 file size is a real signal.

`store/results.py` re-exports these names, so a caller keeps importing them from
the module that owns the aggregate.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from specima.domain.quantity import Measurement, Qualifier, parse_decimal, unit_from_text
from specima.errors import InputError
from specima.records import Record, record


@record
class Result(Record):
    """One reported value for one ordered test."""

    id: str
    sample_test_id: str
    value: str | None
    qualifier: str
    dilution_factor: int
    status: str
    entered_by: str
    verified_by: str | None
    comment: str | None


BELOW_DETECTION = "<"


def read_measurement(
    value: str, qualifier: str, *, unit_text: str, detection_limit: str
) -> Measurement:
    """Read what the analyst typed into a measurement, symbol and all.

    `<0.5` is not the number 0.5: it says the instrument could not see that low,
    which is the `non_detect` qualifier and a comparison against the detection
    limit. Stripping the symbol, as this used to do, turned a detection limit
    into a quantified result. A symbol the model has no qualifier for is refused
    rather than dropped.
    """
    text = value.strip()
    symbol = text[:1]
    number = text[1:].strip() if symbol in {"<", ">"} else text
    if symbol == ">":
        raise InputError(
            "a greater-than value has no qualifier in this model; enter the measured value",
            value=value,
        )
    if symbol == BELOW_DETECTION:
        if qualifier not in {"none", Qualifier.NON_DETECT.value}:
            raise InputError(
                "the value says below the detection limit but the qualifier says otherwise",
                value=value,
                qualifier=qualifier,
            )
        qualifier = Qualifier.NON_DETECT.value
    return Measurement(
        parse_decimal(number),
        unit_from_text(unit_text),
        Qualifier(qualifier),
        Decimal(detection_limit) if qualifier == Qualifier.NON_DETECT.value else None,
    )


def result_from_row(row: Any) -> Result:
    return Result(
        id=row["id"],
        sample_test_id=row["sample_test_id"],
        value=row["value"],
        qualifier=row["qualifier"],
        dilution_factor=int(row["dilution_factor"]),
        status=row["status"],
        entered_by=row["entered_by"],
        verified_by=row["verified_by"],
        comment=row["comment"],
    )
