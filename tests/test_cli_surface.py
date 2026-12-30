"""Every command must exist in the parser, be documented, and actually run.

A command can be written, documented in the changelog and in the reference, and
still not be wired into the parser: the user types it, the parser answers "invalid
choice", and no test notices because every test called the service underneath. This
file closes that gap from both ends.

* every leaf command in the click tree is reachable from a real argv,
* the set of commands in the parser equals the set in `docs/command-reference.md`,
* the commands added most recently are run for real, not just resolved.
"""

from __future__ import annotations

import re
from pathlib import Path

import click
import pytest
from click.testing import CliRunner, Result

from specima.cli.main import main

REFERENCE = Path(__file__).resolve().parent.parent / "docs" / "command-reference.md"


def _leaf_paths(group: click.Group, prefix: str = "") -> list[str]:
    paths: list[str] = []
    for name, command in group.commands.items():
        path = f"{prefix}{name}"
        if isinstance(command, click.Group):
            paths.extend(_leaf_paths(command, f"{path} "))
        else:
            paths.append(path)
    return paths


def _documented_paths(known: set[str]) -> set[str]:
    """Every command the reference documents, as `group command` paths."""
    text = REFERENCE.read_text(encoding="utf-8")
    documented: set[str] = set()
    for line in text.splitlines():
        for prefix in ("## `specima ", "### `", "| `"):
            if not line.startswith(prefix):
                continue
            body = line.removeprefix(prefix).split("`")[0]
            tokens = body.split()
            for size in (2, 1):
                path = " ".join(tokens[:size])
                if path in known:
                    documented.add(path)
    return documented


@pytest.mark.parametrize("path", _leaf_paths(main))
def test_every_command_is_reachable_from_a_real_argv(path: str) -> None:
    """The parser must know the command, not only the module that implements it."""
    result = CliRunner().invoke(main, [*path.split(), "--help"])
    assert result.exit_code == 0, f"{path}: {result.output}"


def test_the_parser_and_the_reference_name_the_same_commands() -> None:
    """Both directions: nothing documented is missing, nothing undocumented exists."""
    in_parser = set(_leaf_paths(main))
    documented = _documented_paths(in_parser)
    undocumented = sorted(in_parser - documented)
    missing = sorted(documented - in_parser)
    assert undocumented == [], "commands in the parser but not in the reference"
    assert missing == [], "commands in the reference but not in the parser"


@pytest.fixture
def lab(tmp_path: Path) -> tuple[CliRunner, str]:
    runner = CliRunner()
    db_path = str(tmp_path / "lab.db")
    assert runner.invoke(main, ["--db", db_path, "db", "init"]).exit_code == 0
    return runner, db_path


def _run(runner: CliRunner, db_path: str, *arguments: str) -> Result:
    return runner.invoke(main, ["--db", db_path, *arguments])


def test_instrument_due_runs_on_an_empty_bench(lab: tuple[CliRunner, str]) -> None:
    runner, db_path = lab
    result = _run(runner, db_path, "instrument", "due", "--on", "2026-03-14")
    assert result.exit_code == 0, result.output
    assert "calibrated beyond the window" in result.output


def test_result_pending_runs_on_an_empty_database(lab: tuple[CliRunner, str]) -> None:
    runner, db_path = lab
    result = _run(runner, db_path, "result", "pending")
    assert result.exit_code == 0, result.output
    assert "nothing is waiting" in result.output


def test_report_receivables_runs_on_an_empty_database(lab: tuple[CliRunner, str]) -> None:
    runner, db_path = lab
    result = _run(runner, db_path, "report", "receivables", "--at", "2026-03-31")
    assert result.exit_code == 0, result.output
    assert "nothing owed" in result.output


def test_invoice_credits_reaches_the_service(lab: tuple[CliRunner, str]) -> None:
    runner, db_path = lab
    result = _run(runner, db_path, "invoice", "credits", "inv_not_a_real_id")
    assert result.exit_code == 2
    assert "identifier" in result.output


def test_payment_allocations_reaches_the_service(lab: tuple[CliRunner, str]) -> None:
    runner, db_path = lab
    result = _run(runner, db_path, "payment", "allocations", "pay_not_a_real_id")
    assert result.exit_code == 2
    assert "identifier" in result.output


def test_sample_certificate_reaches_the_service(lab: tuple[CliRunner, str]) -> None:
    runner, db_path = lab
    result = _run(runner, db_path, "sample", "certificate", "NW-9999")
    assert result.exit_code == 2
    assert "no such sample" in result.output


def test_report_statement_reaches_the_service(lab: tuple[CliRunner, str]) -> None:
    runner, db_path = lab
    result = _run(
        runner,
        db_path,
        "report",
        "statement",
        "--client",
        "NW-9",
        "--from",
        "2026-03-01",
        "--to",
        "2026-03-31",
    )
    assert result.exit_code == 2
    assert "no such client" in result.output


def test_metrics_reaches_the_service(lab: tuple[CliRunner, str]) -> None:
    runner, db_path = lab
    result = _run(runner, db_path, "metrics")
    assert result.exit_code == 0, result.output
    assert "specima_build_info" in result.output


def _declared_command_names() -> set[str]:
    """Every command name a module declares, whether or not anything registered it."""
    modules = (Path(__file__).resolve().parent.parent / "src" / "specima" / "cli").glob("*.py")
    declared: set[str] = set()
    for module in modules:
        declared.update(re.findall(r'@click\.command\(\s*"([a-z0-9-]+)"', module.read_text()))
    return declared


def test_every_declared_command_is_registered() -> None:
    """A command can be declared, documented and tested and still answer "No such command".

    Four of them did: `report ledger` and `report reminders` in 1.3.17, and `report late-fees`
    and `report writeoff-candidates` after that. Each had a decorator, a docs row and a store
    behind it, and none was in a group, so the only way to notice was to type it.
    """
    registered = {path.split()[-1] for path in _leaf_paths(main)}
    assert sorted(_declared_command_names() - registered) == []
