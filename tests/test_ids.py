"""Identifier format, prefixes and ordering."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from specima.clock import FixedClock
from specima.errors import InputError
from specima.ids import BODY_LENGTH, CROCKFORD, PREFIXES, new_id, timestamp_of, validate_id

START = datetime(2026, 3, 14, 7, 40, tzinfo=timezone.utc)


def fixed_random(byte: int = 0x2A):  # type: ignore[no-untyped-def]
    def source(count: int) -> bytes:
        return bytes([byte]) * count

    return source


def test_new_id_has_prefix_and_ulid_body() -> None:
    identifier = new_id("smp", clock=FixedClock(START), random_source=fixed_random())
    head, _, body = identifier.partition("_")
    assert head == "smp"
    assert len(body) == BODY_LENGTH
    assert all(char in CROCKFORD for char in body)


def test_new_id_embeds_the_creation_instant() -> None:
    identifier = new_id("tst", clock=FixedClock(START), random_source=fixed_random())
    assert timestamp_of(identifier) == int(START.timestamp() * 1000)


def test_ids_sort_by_creation_time() -> None:
    clock = FixedClock(START)
    first = new_id("res", clock=clock, random_source=fixed_random(1))
    second = new_id("res", clock=clock.advance(seconds=1), random_source=fixed_random(1))
    assert second > first


def test_random_part_keeps_ids_unique_at_one_instant() -> None:
    clock = FixedClock(START)
    assert len({new_id("clt", clock=clock, random_source=fixed_random(b)) for b in range(8)}) == 8


def test_unknown_prefix_is_refused() -> None:
    with pytest.raises(InputError) as caught:
        new_id("zzz", clock=FixedClock(START))
    assert caught.value.context["prefix"] == "zzz"
    assert "smp" in caught.value.context["known"]


def test_validate_id_checks_prefix_and_body() -> None:
    identifier = new_id("clt", clock=FixedClock(START), random_source=fixed_random())
    assert validate_id("clt", identifier) == identifier
    with pytest.raises(InputError):
        validate_id("smp", identifier)
    with pytest.raises(InputError):
        validate_id("clt", "clt_short")
    with pytest.raises(InputError):
        validate_id("clt", identifier[:-1] + "I")
    with pytest.raises(InputError):
        validate_id("clt", 42)  # type: ignore[arg-type]


def test_timestamp_of_rejects_malformed_bodies() -> None:
    with pytest.raises(InputError):
        timestamp_of("clt_123")


def test_random_source_is_validated() -> None:
    with pytest.raises(InputError):
        new_id("clt", clock=FixedClock(START), random_source=lambda _count: b"short")


def test_every_prefix_is_three_letters_and_described() -> None:
    assert len(PREFIXES) >= 20
    for prefix, description in PREFIXES.items():
        assert len(prefix) == 3
        assert description
