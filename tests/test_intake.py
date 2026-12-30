"""Intake acceptance: seals, temperature, volume and hold time."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from specima.domain.intake import (
    Intake,
    IntakeRules,
    RejectionReason,
    evaluate,
    hold_deadline,
    hold_exceeded,
    minutes_until_deadline,
)
from specima.errors import InputError

COLLECTED = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
RULES = IntakeRules()


def intake(**overrides: object) -> Intake:
    values: dict[str, object] = {
        "collected_at": COLLECTED,
        "received_at": COLLECTED + timedelta(hours=2),
        "hold_hours": 48,
        "sealed": True,
        "temperature_c": Decimal("4.5"),
        "volume_ml": 500,
    }
    values.update(overrides)
    return Intake(**values)  # type: ignore[arg-type]


def test_a_cold_sealed_sample_in_time_is_accepted() -> None:
    decision = evaluate(intake(), RULES)
    assert decision.accepted
    assert decision.summary == "accepted"


def test_an_unsealed_sample_is_rejected() -> None:
    decision = evaluate(intake(sealed=False), RULES)
    assert not decision.accepted
    assert decision.reasons == (RejectionReason.UNSEALED,)


def test_temperature_outside_the_window_is_rejected() -> None:
    assert evaluate(intake(temperature_c=Decimal("12")), RULES).reasons == (
        RejectionReason.TEMPERATURE,
    )
    assert evaluate(intake(temperature_c=Decimal("0")), RULES).reasons == (
        RejectionReason.TEMPERATURE,
    )
    assert evaluate(intake(temperature_c=Decimal("8")), RULES).accepted


def test_a_missing_temperature_is_its_own_reason() -> None:
    assert evaluate(intake(temperature_c=None), RULES).reasons == (RejectionReason.NO_TEMPERATURE,)


def test_too_little_volume_is_rejected() -> None:
    assert evaluate(intake(volume_ml=40), RULES).reasons == (RejectionReason.VOLUME,)
    assert evaluate(intake(volume_ml=None), RULES).accepted


def test_hold_time_is_counted_from_collection() -> None:
    late = intake(received_at=COLLECTED + timedelta(hours=49))
    assert hold_exceeded(late) is True
    assert evaluate(late, RULES).reasons == (RejectionReason.HOLD_EXCEEDED,)
    assert hold_deadline(COLLECTED, 48) == COLLECTED + timedelta(hours=48)
    assert minutes_until_deadline(late) == -60


def test_every_reason_is_reported_together() -> None:
    bad = intake(sealed=False, temperature_c=Decimal("20"), volume_ml=10)
    decision = evaluate(bad, RULES)
    assert decision.reasons == (
        RejectionReason.UNSEALED,
        RejectionReason.TEMPERATURE,
        RejectionReason.VOLUME,
    )
    assert decision.summary.startswith("rejected: unsealed, temperature_out_of_range")


def test_a_wrong_container_is_rejected() -> None:
    decision = evaluate(intake(expected_container="amber glass", container_kind="plastic"), RULES)
    assert decision.reasons == (RejectionReason.WRONG_CONTAINER,)


def test_intake_refuses_impossible_times_and_hold_times() -> None:
    with pytest.raises(InputError):
        intake(received_at=COLLECTED - timedelta(hours=1))
    with pytest.raises(InputError):
        intake(hold_hours=0)
    with pytest.raises(InputError):
        intake(collected_at=datetime(2026, 3, 14, 7, 0))


def test_intake_rules_validate_their_window() -> None:
    with pytest.raises(InputError):
        IntakeRules(temperature_min_c=Decimal(10), temperature_max_c=Decimal(5))
    with pytest.raises(InputError):
        IntakeRules(minimum_volume_ml=-1)
