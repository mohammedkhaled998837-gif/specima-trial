"""The command reference must name every command the CLI exposes."""

from __future__ import annotations

from pathlib import Path

import click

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


def test_every_command_appears_in_the_reference() -> None:
    text = REFERENCE.read_text(encoding="utf-8")
    missing = [path for path in _leaf_paths(main) if path not in text]
    assert missing == []


def test_the_reference_names_the_exit_code_contract() -> None:
    text = REFERENCE.read_text(encoding="utf-8")
    for code in ("`0`", "`1`", "`2`"):
        assert code in text
