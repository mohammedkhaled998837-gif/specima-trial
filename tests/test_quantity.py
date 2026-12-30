"""Measured values: parsing, qualifiers, dilution, units and limit comparison."""

from __future__ import annotations

from decimal import Decimal

import pytest

from specima.domain.limits import Compliance, Limit, evaluate, format_for_report
from specima.domain.quantity import (
    Measurement,
    Qualifier,
    from_instrument,
    parse_decimal,
    parse_measurement,
    round_to_places,
    unit_from_text,
)
from specima.errors import InputError, RuleViolation

MG_L = unit_from_text("mg/L")
UG_L = unit_from_text("ug/L")
MG_KG = unit_from_text("mg/kg")


def test_units_convert_within_a_dimension_only() -> None:
    assert MG_L.convert_to(UG_L) == Decimal(1000)
    assert UG_L.convert_to(MG_L) == Decimal("0.001")
    with pytest.raises(InputError):
        MG_L.convert_to(MG_KG)


def test_unknown_units_are_refused() -> None:
    with pytest.raises(InputError) as caught:
        unit_from_text("ppm")
    assert "mg/L" in caught.value.context["known"]
    with pytest.raises(InputError):
        unit_from_text(5)  # type: ignore[arg-type]


def test_parse_decimal_refuses_floats_exponents_and_junk() -> None:
    assert parse_decimal("12.5") == Decimal("12.5")
    assert parse_decimal(" 0.0001 ") == Decimal("0.0001")
    for bad in ("", "1e3", "1,000", "12.5.1", "abc", "+5"):
        with pytest.raises(InputError):
            parse_decimal(bad)


def test_parse_decimal_limits_significant_digits() -> None:
    with pytest.raises(InputError):
        parse_decimal("1.2345678901234567")


def test_rounding_is_half_up_to_a_fixed_precision() -> None:
    assert round_to_places(Decimal("1.25"), 1) == Decimal("1.3")
    assert round_to_places(Decimal("1.24"), 1) == Decimal("1.2")
    assert round_to_places(Decimal("2.5"), 0) == Decimal("3")
    with pytest.raises(InputError):
        round_to_places(Decimal("1"), -1)


def test_a_non_detect_is_reported_at_the_detection_limit() -> None:
    measurement = parse_measurement("<0.5", unit="mg/L", detection_limit="0.5")
    assert measurement.qualifier is Qualifier.NON_DETECT
    assert measurement.value == Decimal("0.5")
    assert str(measurement) == "<0.5 mg/L"


def test_a_non_detect_needs_its_limit() -> None:
    with pytest.raises(InputError):
        parse_measurement("<0.5", unit="mg/L")


def test_a_value_below_the_limit_must_be_qualified() -> None:
    with pytest.raises(InputError):
        Measurement(Decimal("0.2"), MG_L, Qualifier.NONE, Decimal("0.5"))
    with pytest.raises(InputError):
        Measurement(Decimal("0.2"), MG_L, Qualifier.NON_DETECT, Decimal("0.5"))


def test_estimated_values_carry_a_j_flag() -> None:
    measurement = parse_measurement("12.5 J", unit="mg/L")
    assert measurement.qualifier is Qualifier.ESTIMATED
    assert str(measurement) == "12.5 mg/L J"


def test_measurements_refuse_negative_values() -> None:
    with pytest.raises(InputError):
        Measurement(Decimal("-1"), MG_L)


def test_conversion_keeps_the_qualifier_and_limit() -> None:
    measurement = parse_measurement("<0.5", unit="mg/L", detection_limit="0.5")
    converted = measurement.to_unit(UG_L)
    assert converted.value == Decimal("500.0")
    assert converted.qualifier is Qualifier.NON_DETECT
    assert converted.detection_limit == Decimal("500.0")
    assert str(converted) == "<500 ug/L"


def test_instrument_readings_are_multiplied_back_by_the_dilution() -> None:
    measurement = from_instrument(Decimal("0.04"), 25, unit=MG_L, detection_limit=Decimal("0.02"))
    assert measurement.value == Decimal("1.00")
    assert measurement.qualifier is Qualifier.NONE


def test_a_reading_under_the_limit_after_dilution_is_a_non_detect() -> None:
    measurement = from_instrument(Decimal("0.0005"), 25, unit=MG_L, detection_limit=Decimal("0.02"))
    assert measurement.qualifier is Qualifier.NON_DETECT
    assert measurement.value == Decimal("0.500")


def test_dilution_factor_is_validated() -> None:
    for bad in (0, -2, 1.5, True):
        with pytest.raises(InputError):
            from_instrument(Decimal("1"), bad, unit=MG_L, detection_limit=Decimal("0.1"))  # type: ignore[arg-type]


def test_limits_validate_their_shape() -> None:
    with pytest.raises(InputError):
        Limit("max", MG_L)
    with pytest.raises(InputError):
        Limit("min", MG_L)
    with pytest.raises(InputError):
        Limit("range", MG_L, upper=Decimal(1))
    with pytest.raises(InputError):
        Limit("range", MG_L, lower=Decimal(2), upper=Decimal(1))
    with pytest.raises(InputError):
        Limit("median", MG_L, upper=Decimal(1))


def test_a_ceiling_is_a_pass_or_an_exceedance() -> None:
    ceiling = Limit("max", MG_L, upper=Decimal("1.0"))
    assert evaluate(Measurement(Decimal("0.4"), MG_L), ceiling) is Compliance.PASS
    assert evaluate(Measurement(Decimal("1.0"), MG_L), ceiling) is Compliance.PASS
    assert evaluate(Measurement(Decimal("1.1"), MG_L), ceiling) is Compliance.EXCEED


def test_a_floor_is_a_pass_or_a_shortfall() -> None:
    floor = Limit("min", MG_L, lower=Decimal("6.5"))
    assert evaluate(Measurement(Decimal("7.1"), MG_L), floor) is Compliance.PASS
    assert evaluate(Measurement(Decimal("6.4"), MG_L), floor) is Compliance.BELOW_MINIMUM


def test_a_band_checks_both_sides() -> None:
    band = Limit("range", MG_L, lower=Decimal("6.5"), upper=Decimal("8.5"))
    assert evaluate(Measurement(Decimal("7.2"), MG_L), band) is Compliance.PASS
    assert evaluate(Measurement(Decimal("8.6"), MG_L), band) is Compliance.EXCEED
    assert evaluate(Measurement(Decimal("6.4"), MG_L), band) is Compliance.BELOW_MINIMUM


def test_comparison_converts_the_measurement_into_the_limit_unit() -> None:
    ceiling = Limit("max", MG_L, upper=Decimal("1.0"))
    measurement = Measurement(Decimal("800"), UG_L)
    assert evaluate(measurement, ceiling) is Compliance.PASS
    measurement = Measurement(Decimal("1200"), UG_L)
    assert evaluate(measurement, ceiling) is Compliance.EXCEED


def test_a_non_detect_proves_a_ceiling_but_not_a_floor() -> None:
    ceiling = Limit("max", MG_L, upper=Decimal("1.0"))
    floor = Limit("min", MG_L, lower=Decimal("1.0"))
    non_detect = parse_measurement("<0.5", unit="mg/L", detection_limit="0.5")
    assert evaluate(non_detect, ceiling) is Compliance.PASS
    assert evaluate(non_detect, floor) is Compliance.INDETERMINATE
    band = Limit("range", MG_L, lower=Decimal("0.1"), upper=Decimal("1.0"))
    assert evaluate(non_detect, band) is Compliance.INDETERMINATE


def test_a_rejected_result_cannot_be_compared() -> None:
    rejected = Measurement(Decimal("1"), MG_L, Qualifier.REJECTED)
    with pytest.raises(RuleViolation):
        evaluate(rejected, Limit("max", MG_L, upper=Decimal("2")))


def test_report_formatting_uses_the_reporting_precision() -> None:
    measurement = parse_measurement("1.234", unit="mg/L", detection_limit="0.5")
    assert format_for_report(measurement, places=1) == "1.2"
    assert format_for_report(measurement) == "1.2"
    assert format_for_report(measurement, places=3) == "1.234"
    non_detect = parse_measurement("<0.50", unit="mg/L", detection_limit="0.50")
    assert format_for_report(non_detect) == "<0.50"


def test_measurements_render_as_json_ready_dicts() -> None:
    measurement = parse_measurement("<0.5", unit="mg/L", detection_limit="0.5")
    assert measurement.as_dict() == {
        "value": "0.5",
        "unit": "mg/L",
        "qualifier": "non_detect",
        "text": "<0.5 mg/L",
    }


def test_a_rejected_value_renders_with_its_flag() -> None:
    measurement = Measurement(Decimal("3"), MG_L, Qualifier.REJECTED)
    assert str(measurement) == "3 mg/L R"


def test_a_measurement_value_must_be_a_decimal() -> None:
    with pytest.raises(InputError):
        Measurement(3.5, MG_L)  # type: ignore[arg-type]


def test_a_negative_instrument_reading_is_refused() -> None:
    with pytest.raises(InputError):
        from_instrument(Decimal("-0.1"), 1, unit=MG_L, detection_limit=Decimal("0.05"))


def test_units_reject_non_text_symbols() -> None:
    with pytest.raises(InputError):
        unit_from_text(5)  # type: ignore[arg-type]


def test_a_non_detect_above_a_band_ceiling_is_indeterminate() -> None:
    """``<0.5`` against a band of 0.1..0.4 is not evidence of an exceedance.

    This test used to assert ``EXCEED``, which accuses the client of a violation
    the result does not show: nothing above the detection limit was seen, and the
    method could not look below it. The verdict is ``INDETERMINATE``; the bench has
    to run the test at a lower detection limit. Recorded in the CHANGELOG.
    """
    band = Limit("range", MG_L, lower=Decimal("0.1"), upper=Decimal("0.4"))
    non_detect = parse_measurement("<0.5", unit="mg/L", detection_limit="0.5")
    assert evaluate(non_detect, band) is Compliance.INDETERMINATE


def test_a_non_detect_above_a_ceiling_is_indeterminate_not_an_exceedance() -> None:
    ceiling = Limit("max", MG_L, upper=Decimal("1.0"))
    blind = parse_measurement("<2.0", unit="mg/L", detection_limit="2.0")
    assert evaluate(blind, ceiling) is Compliance.INDETERMINATE
    sharp = parse_measurement("<0.5", unit="mg/L", detection_limit="0.5")
    assert evaluate(sharp, ceiling) is Compliance.PASS


def test_report_formatting_falls_back_to_the_value_precision() -> None:
    measurement = Measurement(Decimal("1.234"), MG_L)
    assert format_for_report(measurement) == "1.234"


def test_a_floor_passes_when_the_value_is_above_it() -> None:
    floor = Limit("min", MG_L, lower=Decimal("6.5"))
    assert evaluate(Measurement(Decimal("6.5"), MG_L), floor) is Compliance.PASS


def test_a_band_failure_below_the_floor_is_reported() -> None:
    band = Limit("range", MG_L, lower=Decimal("2"), upper=Decimal("4"))
    assert evaluate(Measurement(Decimal("1.5"), MG_L), band) is Compliance.BELOW_MINIMUM
