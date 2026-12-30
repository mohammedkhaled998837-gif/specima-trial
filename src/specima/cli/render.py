"""Formatting: text for people, JSON for machines, never a third thing.

Renderers only format. Every value they print has already been decided by the
domain or read from the store, so a renderer that needs to compute something is
a sign the computation is in the wrong layer.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import click

from specima.errors import InputError


def emit(payload: Mapping[str, Any] | Sequence[Any], *, as_json: bool, text: str = "") -> None:
    """Print a payload as JSON, or the prepared text."""
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True, default=str))
        return
    if not text:
        raise InputError("text output was requested but no text was prepared")
    print(text)


def emit_for(
    ctx: click.Context,
    payload: Mapping[str, Any] | Sequence[Any],
    *,
    text: str = "",
) -> None:
    """Emit for the command that is running, honouring the group's ``--json``.

    Every command ends the same way: hand the payload and the rendered text to
    the group's output mode. Reading ``as_json`` in one place means a command
    cannot forget it, and the flag keeps one meaning across the CLI.
    """
    emit(payload, as_json=bool(ctx.obj["as_json"]), text=text)


def table(rows: Iterable[Mapping[str, Any]], columns: Sequence[str], *, empty: str = "none") -> str:
    """Render rows as an aligned table with a header row."""
    materialised = list(rows)
    if not materialised:
        return empty
    widths = {column: len(column) for column in columns}
    for row in materialised:
        for column in columns:
            widths[column] = max(widths[column], len(str(row.get(column, ""))))
    header = "  ".join(column.ljust(widths[column]) for column in columns)
    rule = "  ".join("-" * widths[column] for column in columns)
    lines = [header, rule]
    for row in materialised:
        lines.append(
            "  ".join(str(row.get(column, "")).ljust(widths[column]) for column in columns)
        )
    return "\n".join(lines)


def pair_lines(pairs: Sequence[tuple[str, Any]]) -> str:
    """Render label/value pairs, skipping values that are absent."""
    width = max((len(label) for label, _ in pairs), default=0)
    lines = []
    for label, value in pairs:
        if value is None or value == "":
            continue
        lines.append(f"{label.ljust(width)}  {value}")
    return "\n".join(lines)
