"""Money parsing, formatting, rounding and splitting."""

from __future__ import annotations

from decimal import Decimal

import pytest

from specima.errors import InputError, MoneyError
from specima.money import (
    Money,
    allocate,
    apply_rate,
    format_cents,
    format_cents_plain,
    parse_cents,
    percent_of,
    sum_cents,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0", 0),
        ("0.00", 0),
        ("1", 100),
        ("1.5", 150),
        ("1.50", 150),
        ("1234.56", 123456),
        ("-1234.56", -123456),
        ("  42.10  ", 4210),
        ("9999999999999.99", 999999999999999),
        ("-0.00", 0),
    ],
)
def test_parse_cents_accepts_plain_decimals(text: str, expected: int) -> None:
    assert parse_cents(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "   ", "1.005", "1,000", "$5", "1e3", "1.", ".50", "+5", "abc", "1.2.3", "-"],
)
def test_parse_cents_refuses_anything_else(text: str) -> None:
    with pytest.raises(MoneyError):
        parse_cents(text)


def test_parse_cents_refuses_fractional_cents_with_a_specific_code() -> None:
    with pytest.raises(MoneyError) as caught:
        parse_cents("10.005")
    assert caught.value.code == "SP-1005"
    assert caught.value.context == {"value": "10.005"}


def test_parse_cents_refuses_non_text() -> None:
    with pytest.raises(InputError):
        parse_cents(10)  # type: ignore[arg-type]


def test_parse_cents_refuses_amounts_beyond_the_supported_range() -> None:
    with pytest.raises(MoneyError):
        parse_cents("10000000000000.01")


def test_formatting_for_people_and_for_machines() -> None:
    assert format_cents(0) == "$0.00"
    assert format_cents(5) == "$0.05"
    assert format_cents(123456) == "$1,234.56"
    assert format_cents(-123456) == "-$1,234.56"
    assert format_cents(100, currency="EUR") == "1.00 EUR"
    assert format_cents_plain(123456) == "1234.56"
    assert format_cents_plain(-5) == "-0.05"


def test_formatting_refuses_non_integer_cents() -> None:
    with pytest.raises(MoneyError):
        format_cents(1.5)  # type: ignore[arg-type]
    with pytest.raises(MoneyError):
        format_cents(True)


def test_apply_rate_rounds_half_up_to_whole_cents() -> None:
    assert apply_rate(1000, Decimal("0.0825")) == 83
    assert apply_rate(100, Decimal("0.005")) == 1
    assert apply_rate(100, Decimal("0.004")) == 0
    assert apply_rate(999, "0.5") == 500
    assert apply_rate(1234, 2) == 2468


def test_apply_rate_refuses_negative_rates_and_junk() -> None:
    with pytest.raises(MoneyError):
        apply_rate(100, Decimal("-0.1"))
    with pytest.raises(MoneyError):
        apply_rate(100, "not-a-number")
    with pytest.raises(MoneyError):
        apply_rate(100, 1.5)  # type: ignore[arg-type]
    with pytest.raises(MoneyError):
        apply_rate(100, True)


def test_percent_of_uses_percentage_notation() -> None:
    assert percent_of(1000, "8.25") == 83
    assert percent_of(20000, 10) == 2000
    assert percent_of(0, "12.5") == 0


def test_allocate_uses_largest_remainders() -> None:
    assert allocate(100, [1, 1, 1]) == [34, 33, 33]
    assert allocate(1000, [3, 2]) == [600, 400]
    assert allocate(5, [1, 1, 1]) == [2, 2, 1]
    assert sum(allocate(101, [7, 11, 13])) == 101
    assert allocate(-100, [1, 1, 1]) == [-34, -33, -33]


def test_allocate_refuses_unusable_weights() -> None:
    with pytest.raises(InputError):
        allocate(100, [])
    with pytest.raises(InputError):
        allocate(100, [0, 0])
    with pytest.raises(InputError):
        allocate(100, [1, -1])
    with pytest.raises(InputError):
        allocate(100, [1.5])  # type: ignore[list-item]


def test_sum_cents_totals_and_validates() -> None:
    assert sum_cents([1, 2, 3]) == 6
    assert sum_cents([]) == 0
    with pytest.raises(MoneyError):
        sum_cents([1, "2"])  # type: ignore[list-item]


def test_money_value_object_combines_same_currency_only() -> None:
    a = Money(1000)
    b = Money(250)
    assert (a + b).cents == 1250
    assert (a - b).cents == 750
    assert (-a).cents == -1000
    assert a.times(3).cents == 3000
    assert a.with_rate("0.0825").cents == 83
    assert a.to_dict() == {"cents": 1000, "currency": "USD", "text": "$10.00"}


def test_money_refuses_currency_mismatch_and_junk() -> None:
    with pytest.raises(MoneyError):
        Money(100, "EUR") + Money(100, "USD")
    with pytest.raises(MoneyError):
        Money(100) + 5  # type: ignore[operator]
    with pytest.raises(MoneyError):
        Money(100, "usd")
    with pytest.raises(MoneyError):
        Money(10**16)


def test_money_is_hashable_and_comparable_by_value() -> None:
    assert Money(100) == Money(100)
    assert Money(100) != Money(101)
    assert len({Money(100), Money(100), Money(50)}) == 2
