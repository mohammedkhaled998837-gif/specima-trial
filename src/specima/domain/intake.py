"""Intake: whether a sample can be accepted, and why not.

A sample that arrived warm, unsealed, in the wrong container or past its hold
time cannot be analysed: the result would be about the journey, not the site.
The laboratory rejects it at the counter and says why, because the client needs
to know what to fix on the next visit and the rejection has to survive an audit.

Hold time is counted from collection, not from receipt. A nitrate sample with a
48-hour hold that sat in a courier's van for two days is already expired when it
arrives, however fresh it looks.
"""

from datetime import datetime
from decimal import Decimal
from enum import Enum

from specima.clock import add_hours, elapsed_minutes
from specima.domain.quantity import plain
from specima.errors import InputError
from specima.records import record


class RejectionReason(str, Enum):
    """Why a sample was refused at the counter."""

    UNSEALED = "unsealed"
    TEMPERATURE = "temperature_out_of_range"
    HOLD_EXCEEDED = "hold_time_exceeded"
    VOLUME = "insufficient_volume"
    NO_TEMPERATURE = "temperature_not_recorded"
    WRONG_CONTAINER = "wrong_container"


@record
class IntakeRules:
    """The acceptance window for one matrix."""

    temperature_min_c: Decimal = Decimal(2)
    temperature_max_c: Decimal = Decimal(8)
    minimum_volume_ml: int = 50

    def __post_init__(self) -> None:
        if self.temperature_min_c > self.temperature_max_c:
            raise InputError(
                "temperature window is inverted",
                minimum=plain(self.temperature_min_c),
                maximum=plain(self.temperature_max_c),
            )
        if isinstance(self.minimum_volume_ml, bool) or not isinstance(self.minimum_volume_ml, int):
            raise InputError("minimum volume must be whole millilitres")
        if self.minimum_volume_ml < 0:
            raise InputError("minimum volume must not be negative")


@record
class Intake:
    """What the counter recorded when the sample arrived."""

    collected_at: datetime
    received_at: datetime
    hold_hours: int
    sealed: bool
    temperature_c: Decimal | None
    volume_ml: int | None
    expected_container: str | None = None
    container_kind: str | None = None

    def __post_init__(self) -> None:
        if self.collected_at.tzinfo is None or self.received_at.tzinfo is None:
            raise InputError("intake instants must be timezone-aware")
        if self.received_at < self.collected_at:
            raise InputError(
                "a sample cannot be received before it was collected",
                collected_at=self.collected_at.isoformat(),
                received_at=self.received_at.isoformat(),
            )
        if isinstance(self.hold_hours, bool) or not isinstance(self.hold_hours, int):
            raise InputError("hold time must be whole hours", hold_hours=repr(self.hold_hours))
        if self.hold_hours <= 0:
            raise InputError("hold time must be positive", hold_hours=self.hold_hours)


@record
class IntakeDecision:
    """The counter's answer and the reasons behind it."""

    reasons: tuple[RejectionReason, ...]

    @property
    def accepted(self) -> bool:
        return not self.reasons

    @property
    def summary(self) -> str:
        if self.accepted:
            return "accepted"
        return "rejected: " + ", ".join(reason.value for reason in self.reasons)


def hold_deadline(collected_at: datetime, hold_hours: int) -> datetime:
    """The instant a sample's hold time runs out."""
    return add_hours(collected_at, hold_hours)


def hold_exceeded(intake: Intake) -> bool:
    """True when the sample arrived after its hold time had already run out."""
    return intake.received_at > hold_deadline(intake.collected_at, intake.hold_hours)


def minutes_until_deadline(intake: Intake) -> int:
    """Minutes of hold time left at receipt; negative once it has expired."""
    return elapsed_minutes(
        intake.received_at, hold_deadline(intake.collected_at, intake.hold_hours)
    )


def evaluate(intake: Intake, rules: IntakeRules) -> IntakeDecision:
    """Decide whether the sample can be accepted, listing every reason it cannot."""
    reasons: list[RejectionReason] = []
    if not intake.sealed:
        reasons.append(RejectionReason.UNSEALED)
    if intake.temperature_c is None:
        reasons.append(RejectionReason.NO_TEMPERATURE)
    elif not rules.temperature_min_c <= intake.temperature_c <= rules.temperature_max_c:
        reasons.append(RejectionReason.TEMPERATURE)
    if intake.volume_ml is not None and intake.volume_ml < rules.minimum_volume_ml:
        reasons.append(RejectionReason.VOLUME)
    if hold_exceeded(intake):
        reasons.append(RejectionReason.HOLD_EXCEEDED)
    if (
        intake.expected_container
        and intake.container_kind
        and intake.expected_container != intake.container_kind
    ):
        reasons.append(RejectionReason.WRONG_CONTAINER)
    return IntakeDecision(tuple(reasons))
