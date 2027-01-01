"""Price resolution: negotiated lists, date windows and rush surcharges."""

from __future__ import annotations

from datetime import date

import pytest

from specima.domain.pricing import PriceEntry, invoice_amount, resolve_price
from specima.errors import InputError, RuleViolation

MTA = "mta_nitrate"
ON = date(2026, 3, 14)


def test_without_a_price_list_the_catalog_price_applies() -> None:
    resolved = resolve_price(MTA, ON, catalog_price_cents=2500, entries=[])
    assert resolved.price_cents == 2500
    assert resolved.source == "catalog"
    assert resolved.total_cents == 2500


def test_a_negotiated_price_wins_inside_its_window() -> None:
    entry = PriceEntry(MTA, 1800, 0, date(2026, 1, 1), date(2026, 12, 31))
    resolved = resolve_price(MTA, ON, catalog_price_cents=2500, entries=[entry])
    assert resolved.price_cents == 1800
    assert resolved.source == "price_list"


def test_a_negotiated_price_outside_its_window_is_ignored() -> None:
    entry = PriceEntry(MTA, 1800, 0, date(2026, 1, 1), date(2026, 2, 28))
    resolved = resolve_price(MTA, ON, catalog_price_cents=2500, entries=[entry])
    assert resolved.price_cents == 2500
    assert resolved.source == "catalog"


def test_an_open_ended_price_list_never_expires() -> None:
    entry = PriceEntry(MTA, 1900, 0, date(2026, 1, 1), None)
    assert resolve_price(MTA, ON, catalog_price_cents=2500, entries=[entry]).price_cents == 1900


def test_two_prices_in_force_is_a_rule_violation() -> None:
    entries = [
        PriceEntry(MTA, 1800, 0, date(2026, 1, 1), None),
        PriceEntry(MTA, 1700, 0, date(2026, 3, 1), None),
    ]
    with pytest.raises(RuleViolation) as caught:
        resolve_price(MTA, ON, catalog_price_cents=2500, entries=entries)
    assert caught.value.context["count"] == 2


def test_prices_for_other_tests_are_ignored() -> None:
    entry = PriceEntry("mta_other", 100, 0, date(2026, 1, 1), None)
    resolved = resolve_price(MTA, ON, catalog_price_cents=2500, entries=[entry])
    assert resolved.price_cents == 2500


def test_a_rush_surcharge_is_rounded_once_on_the_total() -> None:
    entry = PriceEntry(MTA, 1001, 250, date(2026, 1, 1), None)
    normal = resolve_price(MTA, ON, catalog_price_cents=2500, entries=[entry])
    rush = resolve_price(MTA, ON, catalog_price_cents=2500, entries=[entry], rush=True)
    assert normal.total_cents == 1001
    assert rush.surcharge_cents == 25
    assert rush.total_cents == 1026


def test_a_rush_test_without_a_surcharge_costs_the_same() -> None:
    rush = resolve_price(MTA, ON, catalog_price_cents=2500, entries=[], rush=True)
    assert rush.total_cents == 2500
    assert rush.surcharge_cents == 0


def test_price_entries_validate_their_fields() -> None:
    with pytest.raises(InputError):
        PriceEntry(MTA, -1)
    with pytest.raises(InputError):
        PriceEntry(MTA, 100, 10_001)
    with pytest.raises(InputError):
        PriceEntry(MTA, 100, 0, date(2026, 3, 1), date(2026, 2, 1))
    with pytest.raises(InputError):
        PriceEntry(MTA, 1.5)  # type: ignore[arg-type]


def test_invoice_amount_multiplies_whole_quantities() -> None:
    assert invoice_amount(3, 2500) == 7500
    with pytest.raises(InputError):
        invoice_amount(0, 2500)
    with pytest.raises(InputError):
        invoice_amount(2, -1)


def test_resolution_needs_a_date() -> None:
    with pytest.raises(InputError):
        resolve_price(MTA, "2026-03-14", catalog_price_cents=1, entries=[])  # type: ignore[arg-type]
