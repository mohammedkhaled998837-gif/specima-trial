"""Westgard rules over control results."""

from __future__ import annotations

from decimal import Decimal

import pytest

from specima.domain.qc import ControlPoint, Verdict, evaluate_history, evaluate_run
from specima.errors import InputError

MEAN = Decimal(10)
SD = Decimal(1)


def point(value: str, *, mean: Decimal = MEAN, sd: Decimal = SD) -> ControlPoint:
    return ControlPoint(Decimal(value), mean, sd)


def test_a_control_within_one_sd_passes() -> None:
    judgement = evaluate_history([point("10.4")])
    assert judgement.verdict is Verdict.PASS
    assert judgement.rule is None
    assert judgement.blocks_release is False


def test_one_control_beyond_three_sd_fails() -> None:
    judgement = evaluate_history([point("13.2")])
    assert judgement.verdict is Verdict.FAIL
    assert judgement.rule == "1-3s"
    assert judgement.blocks_release is True


def test_one_control_beyond_two_sd_warns() -> None:
    judgement = evaluate_history([point("12.4")])
    assert judgement.verdict is Verdict.WARN
    assert judgement.rule == "1-2s"
    assert judgement.blocks_release is False


def test_two_controls_beyond_two_sd_on_one_side_fail() -> None:
    history = [point("12.2"), point("12.4")]
    judgement = evaluate_history(history)
    assert judgement.verdict is Verdict.FAIL
    assert judgement.rule == "2-2s"


def test_two_controls_beyond_two_sd_on_opposite_sides_warn() -> None:
    history = [point("12.2"), point("7.8")]
    judgement = evaluate_history(history)
    assert judgement.verdict is Verdict.WARN
    assert judgement.rule == "1-2s"


def test_four_controls_beyond_one_sd_on_one_side_fail() -> None:
    history = [point("11.2"), point("11.3"), point("11.1"), point("11.4")]
    judgement = evaluate_history(history)
    assert judgement.verdict is Verdict.FAIL
    assert judgement.rule == "4-1s"


def test_ten_controls_on_one_side_fail() -> None:
    history = [point("10.1") for _ in range(9)] + [point("10.2")]
    judgement = evaluate_history(history)
    assert judgement.verdict is Verdict.FAIL
    assert judgement.rule == "10x"


def test_nine_controls_on_one_side_still_pass() -> None:
    history = [point("10.1") for _ in range(9)]
    assert evaluate_history(history).verdict is Verdict.PASS


def test_a_run_with_two_levels_four_sd_apart_fails() -> None:
    low = point("4.5", mean=Decimal(7), sd=Decimal(1))
    high = point("12.5", mean=Decimal(10), sd=Decimal(1))
    judgement = evaluate_run([low, high])
    assert judgement.verdict is Verdict.FAIL
    assert judgement.rule == "R-4s"


def test_a_run_with_two_levels_close_together_passes() -> None:
    low = point("7.2", mean=Decimal(7), sd=Decimal(1))
    high = point("10.5", mean=Decimal(10), sd=Decimal(1))
    judgement = evaluate_run([low, high])
    assert judgement.verdict is Verdict.PASS


def test_a_warning_in_a_run_is_reported_but_does_not_block() -> None:
    judgement = evaluate_run([point("12.3")])
    assert judgement.verdict is Verdict.WARN
    assert judgement.blocks_release is False


def test_controls_need_a_positive_sd_and_decimal_values() -> None:
    with pytest.raises(InputError):
        ControlPoint(Decimal("1"), Decimal("1"), Decimal("0"))
    with pytest.raises(InputError):
        ControlPoint(1.0, MEAN, SD)  # type: ignore[arg-type]
    with pytest.raises(InputError):
        ControlPoint(Decimal("-1"), MEAN, SD)


def test_an_empty_history_is_an_input_error() -> None:
    with pytest.raises(InputError):
        evaluate_history([])
    with pytest.raises(InputError):
        evaluate_run([])


def test_the_judgement_renders_for_json() -> None:
    judgement = evaluate_history([point("12.4")])
    payload = judgement.as_dict()
    assert payload["verdict"] == "warn"
    assert payload["rule"] == "1-2s"
    assert payload["z"] == "2.4"
    assert isinstance(payload["detail"], str)
