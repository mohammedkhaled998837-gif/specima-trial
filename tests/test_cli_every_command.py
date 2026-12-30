"""Every command, run once, with the least argv the parser accepts.

A command can be in the parser, documented, and still broken: a required option
the body never reads, a parameter passed twice, a name that no longer exists. The
per-command tests do not catch it because they call the commands somebody thought
to test.

This walks the click tree, builds the smallest legal argv for each leaf from the
parser's own declarations, and runs it against a seeded database. What is required
of the answer is not success - most of these calls are nonsense and are supposed
to be refused - but that the command *answers*: an exit status of 0, 1 or 2, a
message, and no exception other than the one that carries the status. A new
command is covered the moment it is registered.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import click
import pytest
from click.testing import CliRunner, Result

from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
ANSWERS = {0, 1, 2}


def _leaves(
    group: click.Group, prefix: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], click.Command]]:
    found: list[tuple[tuple[str, ...], click.Command]] = []
    for name, command in group.commands.items():
        path = (*prefix, name)
        if isinstance(command, click.Group):
            found.extend(_leaves(command, path))
        else:
            found.append((path, command))
    return found


def _value(parameter: click.Parameter, directory: Path) -> str:
    """A plausible value for one parameter, from what the parser declares."""
    declared = parameter.type
    if isinstance(declared, click.Choice):
        return str(declared.choices[0])
    if isinstance(declared, click.Path):
        return str(directory / "out.txt")
    if isinstance(declared, click.types.IntParamType):
        return "1"
    return _BY_NAME.get(_kind(parameter), "1")


def _kind(parameter: click.Parameter) -> str:
    """Which family of value a parameter's name asks for."""
    name = parameter.name or ""
    if name.endswith("_at") or name in {"on", "due", "since", "until", "at"}:
        return "instant"
    if name.endswith("_date") or name in {"from", "to", "on_date"}:
        return "date"
    if name in {"amount", "value", "price"}:
        return "money"
    if name.endswith("_id") or name in {"code", "sample"}:
        return "code"
    return "other"


_BY_NAME = {
    "instant": "2026-03-14T07:00:00Z",
    "date": "2026-03-14",
    "money": "1.00",
    "code": "NW-0001",
    "other": "1",
}


def _minimal_argv(command: click.Command, directory: Path) -> list[str]:
    argv: list[str] = []
    for parameter in command.params:
        if isinstance(parameter, click.Argument):
            if parameter.nargs == -1:
                continue
            argv.append(_value(parameter, directory))
        elif isinstance(parameter, click.Option):
            if parameter.is_flag or parameter.count or not parameter.required:
                continue
            argv.extend([parameter.opts[0], _value(parameter, directory)])
    return argv


def _bytes(byte: bytes) -> Callable[[int], bytes]:
    """A deterministic byte source for one identifier, typed for mypy."""
    return lambda count: byte * count


def _seed(db_path: Path) -> None:
    """One client, one sample and one released test: enough to be acted on."""
    database = Database(db_path, CLOCK).open()
    now = format_instant(START)
    ids = {
        name: new_id(prefix, clock=CLOCK, random_source=_bytes(byte))
        for name, prefix, byte in (
            ("client", "clt", b"\x01"),
            ("analyte", "ana", b"\x02"),
            ("method", "mth", b"\x03"),
            ("method_analyte", "mta", b"\x04"),
            ("sample", "smp", b"\x05"),
            ("test", "tst", b"\x06"),
        )
    }
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-0001', 'Northline', 500, 30, ?, ?)
        """,
        (ids["client"], now, now),
    )
    database.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (ids["analyte"], now),
    )
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (ids["method"], now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (ids["method_analyte"], ids["method"], ids["analyte"], now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (ids["sample"], ids["client"], now, now),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (ids["test"], ids["sample"], ids["method_analyte"]),
    )
    database.close()


@pytest.fixture(scope="module")
def seeded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("every-command")
    db_path = directory / "lab.db"
    assert CliRunner().invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    _seed(db_path)
    return db_path


def _answered(result: Result) -> bool:
    """Whether the command answered rather than crashing on its own code."""
    if not isinstance(result.exception, (SystemExit, type(None))):
        return False
    return result.exit_code in ANSWERS


def test_every_command_answers_its_minimal_argv(seeded: Path, tmp_path: Path) -> None:
    runner = CliRunner()
    broken: list[str] = []
    for path, command in _leaves(main):
        argv = ["--db", str(seeded), *path, *_minimal_argv(command, tmp_path)]
        result = runner.invoke(main, argv)
        if not _answered(result):
            broken.append(f"{' '.join(path)} -> exit {result.exit_code}: {result.exception!r}")
    assert not broken, "commands that crashed instead of answering:\n" + "\n".join(broken)


def test_every_command_says_something(seeded: Path, tmp_path: Path) -> None:
    """An answer with no words is not an answer a person can act on."""
    runner = CliRunner()
    silent: list[str] = []
    for path, command in _leaves(main):
        argv = ["--db", str(seeded), *path, *_minimal_argv(command, tmp_path)]
        result = runner.invoke(main, argv)
        if result.exit_code == 0 and not result.output.strip():
            silent.append(" ".join(path))
    assert not silent, "commands that answered with nothing: " + ", ".join(silent)
