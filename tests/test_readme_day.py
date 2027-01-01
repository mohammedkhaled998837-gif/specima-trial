"""The quick start in the README runs as written, on a database that does not exist yet."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest
from click.testing import CliRunner

import desk_day
from specima.cli.main import main

README = Path(__file__).resolve().parent.parent / "README.md"


def _steps() -> list[str]:
    section = README.read_text(encoding="utf-8").split("## Quick start", 1)[1]
    block = section.split("```bash\n", 1)[1].split("\n```", 1)[0]
    joined = block.replace("\\\n", " ").splitlines()
    return [step for step in joined if "specima " in step]


def test_the_quick_start_ends_in_a_paid_bill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SPECIMA_DB", str(tmp_path / "lab.db"))
    monkeypatch.setenv("SPECIMA_ACTOR", "nour")
    day = desk_day.OPENING.date().isoformat()
    known = {"DAY": day, "MONTH": day[:7], "DAY%%-*": day[:4]}
    runner = CliRunner()

    def run(command: str) -> str:
        result = runner.invoke(main, shlex.split(command)[1:])
        assert result.exit_code == 0, (command, result.output)
        return result.output

    steps = _steps()
    assert len(steps) > 20
    for step in steps:
        kept = re.fullmatch(r"([A-Z]+)=\$\((.*) \| new_id\)", step)
        command = kept[2] if kept else step
        command = re.sub(
            r"\$(?:\{([^}]+)\}|([A-Z]+))", lambda name: known[name[1] or name[2]], command
        )
        printed = run(command)
        if kept:
            found = re.search(r"^id +(\S+)", printed, re.MULTILINE)
            assert found, printed
            known[kept[1]] = found[1]
        if "bill-all" in command:
            row = printed.splitlines()[2].split()
            assert row[-5:] == ["issued", "1", "2500", "125", "2625"]
    (invoice,) = json.loads(run("specima --json invoice list"))
    assert (invoice["status"], invoice["outstanding_cents"]) == ("paid", 0)
