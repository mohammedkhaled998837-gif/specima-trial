"""Explicit state machines.

A laboratory's expensive mistakes are moves that should not have been allowed:
releasing a result from a run whose quality control failed, verifying a result
that was never entered, invoicing a cancelled test, receiving a sample that was
already rejected.

Each entity declares its states and the moves between them here, and every write
asks the machine first. An undeclared move raises :class:`StateError` carrying
the state it was in and the action it was asked to take.
"""

from collections.abc import Mapping
from enum import Enum

from specima.errors import InputError, StateError
from specima.records import record


@record
class Move:
    """One allowed transition."""

    action: str
    sources: frozenset[str]
    target: str


@record
class StateMachine:
    """The declared states of one entity and the moves between them."""

    entity: str
    initial: str
    terminal: frozenset[str]
    moves: tuple[Move, ...]

    def __post_init__(self) -> None:
        states = self.states
        if self.initial not in states:
            raise InputError("initial state is not declared", entity=self.entity)
        for state in self.terminal:
            if state not in states:
                raise InputError("terminal state is not declared", entity=self.entity, state=state)
        actions = [move.action for move in self.moves]
        if len(actions) != len(set(actions)):
            raise InputError("an action is declared twice", entity=self.entity)
        for move in self.moves:
            if move.target not in states:
                raise InputError(
                    "a move targets an undeclared state", entity=self.entity, action=move.action
                )
            unknown = move.sources - states
            if unknown:
                raise InputError(
                    "a move starts from an undeclared state",
                    entity=self.entity,
                    action=move.action,
                    states=sorted(unknown),
                )
            if move.sources & self.terminal:
                raise InputError(
                    "a terminal state has an outgoing move",
                    entity=self.entity,
                    action=move.action,
                )

    @property
    def states(self) -> frozenset[str]:
        collected: set[str] = {self.initial}
        for move in self.moves:
            collected.update(move.sources)
            collected.add(move.target)
        return frozenset(collected)

    def move_named(self, action: str) -> Move:
        for move in self.moves:
            if move.action == action:
                return move
        raise InputError(
            "unknown action",
            entity=self.entity,
            action=action,
            known=sorted(move.action for move in self.moves),
        )

    def target_for(self, action: str, current: str) -> str:
        """The state ``action`` leads to from ``current``, or :class:`StateError`."""
        move = self.move_named(action)
        if current not in move.sources:
            raise StateError(
                "action is not allowed from this state",
                entity=self.entity,
                action=action,
                state=current,
                allowed_from=sorted(move.sources),
            )
        return move.target

    def allows(self, action: str, current: str) -> bool:
        return current in self.move_named(action).sources

    def actions_from(self, state: str) -> list[str]:
        """Every action available in ``state``, sorted, for help text."""
        return sorted(move.action for move in self.moves if state in move.sources)


def _machine(
    entity: str,
    initial: str,
    terminal: tuple[str, ...],
    moves: Mapping[str, tuple[tuple[str, ...], str]],
) -> StateMachine:
    return StateMachine(
        entity=entity,
        initial=initial,
        terminal=frozenset(terminal),
        moves=tuple(
            Move(action=action, sources=frozenset(sources), target=target)
            for action, (sources, target) in moves.items()
        ),
    )


SAMPLE = _machine(
    "sample",
    initial="registered",
    terminal=("rejected", "disposed"),
    moves={
        "receive": (("registered",), "received"),
        "reject": (("registered", "received"), "rejected"),
        "start_testing": (("received",), "in_testing"),
        "finish_testing": (("in_testing",), "resulted"),
        # The only backward move in any machine: a test that went back to the
        # worklist takes its sample back to in_testing with it.
        "reopen": (("resulted",), "in_testing"),
        "verify": (("resulted",), "verified"),
        "release": (("verified",), "released"),
        "archive": (("released",), "archived"),
        "dispose": (("archived", "released"), "disposed"),
    },
)

SAMPLE_TEST = _machine(
    "sample_test",
    initial="ordered",
    terminal=("released", "cancelled"),
    moves={
        "schedule": (("ordered",), "scheduled"),
        "start": (("scheduled",), "running"),
        "result": (("running",), "resulted"),
        "verify": (("resulted",), "verified"),
        "release": (("verified",), "released"),
        "cancel": (("ordered", "scheduled"), "cancelled"),
        "requeue": (("running",), "scheduled"),
        # A test in flight on a run that is being abandoned cannot be cancelled -
        # `cancel` is refused while work is under way - but it has to leave the
        # worklist with the run, so the abandon path has its own move.
        "abandon": (("running",), "cancelled"),
    },
)

RUN = _machine(
    "run",
    initial="planned",
    terminal=("completed", "aborted"),
    moves={
        "start": (("planned",), "running"),
        "complete": (("running",), "completed"),
        "abort": (("planned", "running"), "aborted"),
    },
)

RESULT = _machine(
    "result",
    initial="draft",
    terminal=(),
    moves={
        "verify": (("draft",), "verified"),
        "release": (("verified",), "released"),
        "amend": (("released",), "amended"),
        "reverify": (("amended",), "verified"),
    },
)

INVOICE = _machine(
    "invoice",
    initial="draft",
    terminal=("paid", "void"),
    moves={
        "issue": (("draft",), "issued"),
        "part_pay": (("issued",), "part_paid"),
        "settle": (("issued", "part_paid"), "paid"),
        "void": (("draft", "issued"), "void"),
    },
)

PAYMENT = _machine(
    "payment",
    initial="received",
    terminal=("reversed",),
    moves={
        "allocate": (("received",), "allocated"),
        "reverse": (("received", "allocated"), "reversed"),
    },
)

QUOTE = _machine(
    "quote",
    initial="draft",
    terminal=("accepted", "declined", "expired"),
    moves={
        "send": (("draft",), "sent"),
        "accept": (("sent",), "accepted"),
        "decline": (("sent",), "declined"),
        "expire": (("sent",), "expired"),
    },
)

MACHINES: dict[str, StateMachine] = {
    machine.entity: machine
    for machine in (SAMPLE, SAMPLE_TEST, RUN, RESULT, INVOICE, PAYMENT, QUOTE)
}


def machine_for(entity: str) -> StateMachine:
    try:
        return MACHINES[entity]
    except KeyError as exc:
        raise InputError("unknown entity", entity=entity, known=sorted(MACHINES)) from exc


def advance(entity: str, current: str, action: str) -> str:
    """Apply ``action`` to ``current`` and return the new state."""
    return machine_for(entity).target_for(action, current)


def is_terminal(entity: str, state: str) -> bool:
    machine = machine_for(entity)
    if state not in machine.states:
        raise InputError("unknown state", entity=entity, state=state)
    return state in machine.terminal


def ensure_state(entity: str, state: str) -> str:
    machine = machine_for(entity)
    if state not in machine.states:
        raise InputError("unknown state", entity=entity, state=state, known=sorted(machine.states))
    return state


def status_of(enum_class: type[Enum], value: str) -> Enum:
    """Parse a stored status into its enum member."""
    try:
        return enum_class(value)
    except ValueError as exc:
        raise InputError(
            "unknown status", value=value, known=[str(member.value) for member in enum_class]
        ) from exc
