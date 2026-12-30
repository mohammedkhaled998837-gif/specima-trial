"""Quality control: the Westgard rules that gate a run.

A run of samples is only evidence if the controls that ran beside them behaved.
The laboratory's rule set here is the classic Westgard set, applied to the
chronological history of one control material at one level:

* ``1-3s``  one control more than three standard deviations from its mean: fail.
* ``2-2s``  two consecutive controls more than two SD away on the same side: fail.
* ``R-4s``  two controls in the same run more than four SD apart: fail.
* ``4-1s``  four consecutive controls more than one SD away on the same side: fail.
* ``10x``   ten consecutive controls on the same side of the mean: fail.
* ``1-2s``  one control more than two SD away: a warning, not a rejection.

A warning does not stop a run. A failure does: the run is not released, and the
samples in it are re-run. Everything here is pure arithmetic over
:class:`~decimal.Decimal`, so a control chart recomputed tomorrow gives the same
verdict it gave today.
"""

from collections.abc import Sequence
from decimal import Decimal
from enum import Enum

from specima.domain.quantity import plain
from specima.errors import InputError
from specima.records import record

WARNING_RULES = frozenset({"1-2s"})
FAILURE_RULES = frozenset({"1-3s", "2-2s", "R-4s", "4-1s", "10x"})


class Verdict(str, Enum):
    """What the controls say about a run."""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


@record
class ControlPoint:
    """One control result with the mean and SD of its material and level."""

    value: Decimal
    mean: Decimal
    sd: Decimal
    label: str = ""

    def __post_init__(self) -> None:
        for name, number in (("value", self.value), ("mean", self.mean), ("sd", self.sd)):
            if not isinstance(number, Decimal):
                raise InputError(f"control {name} must be a Decimal", value=repr(number))
        if self.sd <= 0:
            raise InputError("control SD must be positive", sd=plain(self.sd))
        if self.value < 0:
            raise InputError("control value must not be negative", value=plain(self.value))

    @property
    def z(self) -> Decimal:
        """How many standard deviations from the mean this control sits."""
        return (self.value - self.mean) / self.sd

    @property
    def side(self) -> int:
        """``1`` above the mean, ``-1`` below it, ``0`` exactly on it."""
        if self.value > self.mean:
            return 1
        if self.value < self.mean:
            return -1
        return 0


@record
class Judgement:
    """The verdict for a run and the rule that produced it."""

    verdict: Verdict
    rule: str | None
    z: Decimal
    detail: str

    @property
    def blocks_release(self) -> bool:
        return self.verdict is Verdict.FAIL

    def as_dict(self) -> dict[str, str | None]:
        return {
            "verdict": self.verdict.value,
            "rule": self.rule,
            "z": plain(self.z.normalize()),
            "detail": self.detail,
        }


def evaluate_history(history: Sequence[ControlPoint]) -> Judgement:
    """Judge the newest control against the controls that came before it."""
    if not history:
        raise InputError("a verdict needs at least one control result")
    latest = history[-1]
    z = latest.z
    magnitude = abs(z)
    if magnitude >= 3:
        return Judgement(Verdict.FAIL, "1-3s", z, f"{plain(round(z, 2))} SD from the mean")
    if _same_side_over(history, count=2, threshold=Decimal(2)):
        return Judgement(Verdict.FAIL, "2-2s", z, "two controls more than 2 SD on one side")
    if _same_side_over(history, count=4, threshold=Decimal(1)):
        return Judgement(Verdict.FAIL, "4-1s", z, "four controls more than 1 SD on one side")
    if _same_side_count(history) >= 10:
        return Judgement(Verdict.FAIL, "10x", z, "ten controls on one side of the mean")
    if magnitude > 2:
        return Judgement(Verdict.WARN, "1-2s", z, f"{plain(round(z, 2))} SD from the mean")
    return Judgement(Verdict.PASS, None, z, "within limits")


def evaluate_run(controls: Sequence[ControlPoint]) -> Judgement:
    """Judge a run's controls, including the across-level R-4s rule."""
    if not controls:
        raise InputError("a verdict needs at least one control result")
    worst = Judgement(Verdict.PASS, None, controls[-1].z, "within limits")
    for point in controls:
        verdict = evaluate_history([point])
        if verdict.verdict is Verdict.FAIL:
            return verdict
        if verdict.verdict is Verdict.WARN:
            worst = verdict
    spread = _widest_spread(controls)
    if spread is not None and spread > 4:
        return Judgement(
            Verdict.FAIL, "R-4s", controls[-1].z, f"controls {plain(round(spread, 2))} SD apart"
        )
    return worst


def _widest_spread(controls: Sequence[ControlPoint]) -> Decimal | None:
    if len(controls) < 2:
        return None
    zs = [point.z for point in controls]
    return max(zs) - min(zs)


def _same_side_over(history: Sequence[ControlPoint], *, count: int, threshold: Decimal) -> bool:
    if len(history) < count:
        return False
    window = history[-count:]
    sides = {point.side for point in window}
    if len(sides) != 1 or 0 in sides:
        return False
    return all(abs(point.z) > threshold for point in window)


def _same_side_count(history: Sequence[ControlPoint]) -> int:
    """How many of the newest controls sit on the same side of their means."""
    if not history:
        return 0
    side = history[-1].side
    if side == 0:
        return 0
    streak = 0
    for point in reversed(history):
        if point.side != side:
            break
        streak += 1
    return streak
