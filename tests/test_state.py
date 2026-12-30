"""State machines: declared moves, refusals and reachability."""

from __future__ import annotations

from pathlib import Path

import pytest

from specima.domain.state import (
    MACHINES,
    RESULT,
    SAMPLE,
    Move,
    StateMachine,
    advance,
    ensure_state,
    is_terminal,
    machine_for,
)
from specima.errors import InputError, StateError


def test_every_machine_starts_from_a_declared_state() -> None:
    for machine in MACHINES.values():
        assert machine.initial in machine.states


def test_a_move_advances_and_refuses_illegal_sources() -> None:
    assert advance("sample", "registered", "receive") == "received"
    with pytest.raises(StateError) as caught:
        advance("sample", "released", "receive")
    assert caught.value.context["entity"] == "sample"
    assert caught.value.context["state"] == "released"
    assert caught.value.context["allowed_from"] == ["registered"]


def test_unknown_actions_and_entities_are_input_errors() -> None:
    with pytest.raises(InputError) as caught:
        advance("sample", "registered", "teleport")
    assert "receive" in caught.value.context["known"]
    with pytest.raises(InputError):
        machine_for("spaceship")


def test_terminal_states_have_no_way_out() -> None:
    for machine in MACHINES.values():
        for state in machine.terminal:
            assert machine.actions_from(state) == []
            assert is_terminal(machine.entity, state)


def test_is_terminal_rejects_unknown_states() -> None:
    with pytest.raises(InputError):
        is_terminal("sample", "somewhere")


def test_ensure_state_validates_and_returns() -> None:
    assert ensure_state("sample", "received") == "received"
    with pytest.raises(InputError):
        ensure_state("sample", "wandering")


def test_a_result_can_be_amended_but_not_un_released() -> None:
    assert is_terminal("result", "released") is False
    assert advance("result", "draft", "verify") == "verified"
    assert advance("result", "verified", "release") == "released"
    assert advance("result", "released", "amend") == "amended"
    assert advance("result", "amended", "reverify") == "verified"
    with pytest.raises(StateError):
        advance("result", "released", "verify")


def test_a_sample_cannot_be_released_without_verification() -> None:
    with pytest.raises(StateError):
        advance("sample", "resulted", "release")
    assert advance("sample", "resulted", "verify") == "verified"


def test_a_running_test_can_be_requeued_but_not_cancelled() -> None:
    assert advance("sample_test", "running", "requeue") == "scheduled"
    with pytest.raises(StateError):
        advance("sample_test", "running", "cancel")


def test_duplicate_actions_and_bad_targets_are_refused_at_declaration() -> None:

    with pytest.raises(InputError):
        StateMachine(
            entity="toy",
            initial="a",
            terminal=frozenset(),
            moves=(Move("go", frozenset({"a"}), "b"), Move("go", frozenset({"b"}), "a")),
        )
    with pytest.raises(InputError):
        StateMachine(
            entity="toy",
            initial="a",
            terminal=frozenset({"nowhere"}),
            moves=(Move("go", frozenset({"a"}), "b"),),
        )
    with pytest.raises(InputError):
        StateMachine(
            entity="toy",
            initial="a",
            terminal=frozenset({"b"}),
            moves=(Move("go", frozenset({"a"}), "b"), Move("back", frozenset({"b"}), "a")),
        )


def test_actions_from_lists_the_available_moves() -> None:
    assert SAMPLE.actions_from("registered") == ["receive", "reject"]
    assert RESULT.actions_from("draft") == ["verify"]


def test_a_quote_is_answered_only_while_it_stands() -> None:
    assert advance("quote", "draft", "send") == "sent"
    assert advance("quote", "sent", "accept") == "accepted"
    assert advance("quote", "sent", "decline") == "declined"
    assert advance("quote", "sent", "expire") == "expired"
    with pytest.raises(StateError):
        advance("quote", "draft", "accept")
    with pytest.raises(StateError):
        advance("quote", "accepted", "decline")


def test_a_running_test_can_be_abandoned_but_not_cancelled() -> None:
    """Aborting a run has to take its in-flight tests off the worklist.

    `cancel` stays refused while work is under way - that is the rule that stops a
    test being dropped mid-run by mistake - and the abandon path has its own move.
    """
    assert advance("sample_test", "running", "abandon") == "cancelled"
    assert advance("sample_test", "scheduled", "cancel") == "cancelled"
    with pytest.raises(StateError):
        advance("sample_test", "running", "cancel")
    with pytest.raises(StateError):
        advance("sample_test", "ordered", "abandon")


# A move that no caller can reach is a rule nothing enforces. This list is the
# recorded exception: each entry says which move, and why it is declared while
# nothing uses it yet. A move that appears in neither place fails the test below,
# so dead state is a decision rather than an oversight.
#
# The check is a search for the action's name in the source outside the state
# machine, so it sees an action that no file mentions at all and cannot see a move
# whose name is shared with another entity's action (`verify`, `release`, `start`
# are used by other machines). It is a floor, not a proof.
DECLARED_BUT_UNUSED = {
    "sample:start_testing": (
        "DEFECT, recorded rather than hidden: nothing advances a sample from "
        "`received` to `in_testing`. It is the first step of the sample rollup that "
        "was never built, and without it `sample archive` and `sample dispose` are "
        "unreachable on a real database - the CLI test that exercises archiving sets "
        "`status = 'released'` with raw SQL to get there. The rule that turns a "
        "sample's tests into its own status is a domain decision, so the move stays "
        "declared and unused until it is taken."
    ),
    "sample:finish_testing": (
        "DEFECT, the second step of the same missing rollup: nothing moves a sample "
        "from `in_testing` to `resulted`. See sample:start_testing."
    ),
    "sample_test:requeue": (
        "a test in flight goes back on the worklist when the run it was on stops. "
        "Nothing calls it yet: `run abort` cancels its in-flight tests (the `abandon` "
        "move) and a cancelled test is terminal, so the only path to a requeue today "
        "is a run that stops without being aborted, which no command produces. "
        "Recorded here, with the changelog entry, so the gap is visible instead of "
        "being a move every reader assumes something calls."
    ),
}


def _callers_text() -> str:
    """Every source file except the state machine's own declarations."""
    root = Path(__file__).resolve().parent.parent / "src"
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*.py"))
        if path.name != "state.py"
    )


@pytest.mark.parametrize(
    ("entity", "action"),
    sorted(
        (machine.entity, move.action) for machine in MACHINES.values() for move in machine.moves
    ),
)
def test_every_declared_move_has_a_caller_or_a_recorded_reason(entity: str, action: str) -> None:
    if f"{entity}:{action}" in DECLARED_BUT_UNUSED:
        return
    assert f'"{action}"' in _callers_text(), (
        f"{entity} declares the move {action!r} and nothing outside the state machine "
        "mentions it: either call it, delete it, or record it in DECLARED_BUT_UNUSED"
    )
