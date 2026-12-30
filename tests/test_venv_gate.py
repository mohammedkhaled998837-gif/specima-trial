"""The clean-environment gate installs the package with every extra it declares.

The point of the gate is that it does not inherit the developer's environment, so the
one thing that must not go wrong quietly is the list of extras: a group the script
misses is a group that is never installed, and the gate would pass while the package
still could not be installed from scratch.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("venv_gate", ROOT / "scripts" / "venv_gate.py")
assert SPEC is not None
assert SPEC.loader is not None
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def test_every_declared_extra_is_named() -> None:
    assert gate.extras() == ["dev"]


def test_the_install_target_is_the_project_with_its_extras() -> None:
    target = gate.install_target()
    assert target.startswith(str(ROOT))
    assert target.endswith("[dev]")


def test_a_project_with_no_extras_installs_plainly(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "x"\n', encoding="utf-8")
    assert gate.extras(pyproject) == []


def test_two_groups_are_both_installed(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[project]\nname = "x"\n\n[project.optional-dependencies]\n'
        'dev = [\n  "pytest",\n]\ndocs = [\n  "mkdocs",\n]\n',
        encoding="utf-8",
    )
    assert gate.extras(pyproject) == ["dev", "docs"]
