#!/usr/bin/env python3
"""Install the package into an empty environment and run the suite there.

A test suite that passes on the machine that built it proves the machine, not the
package: an optional dependency that happens to be installed, a version pinned in the
developer's environment, an import that only resolves because the source tree is on the
path. This script builds a virtual environment from nothing, installs the project into
it - with every extra the project declares - and runs the suite with that interpreter,
so a package that cannot be installed from scratch fails before it is tagged.

    python scripts/venv_gate.py            # install and test
    python scripts/venv_gate.py --keep     # leave the environment behind for a look
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUP_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+\s*=\s*\[")


def extras(pyproject: Path = ROOT / "pyproject.toml") -> list[str]:
    """The optional dependency groups the project declares, as pip extras."""
    text = pyproject.read_text(encoding="utf-8")
    marker = "[project.optional-dependencies]"
    if marker not in text:
        return []
    body = text.split(marker, 1)[1]
    body = body.split("\n[", 1)[0]
    names: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        # A group is declared as `name = [` and its requirements follow on their own
        # lines, so only the line that opens a list names an extra.
        if GROUP_PATTERN.match(stripped):
            names.append(stripped.split("=", 1)[0].strip())
    return names


def install_target() -> str:
    """The project plus every extra it declares, as one pip requirement."""
    declared = extras()
    return str(ROOT) + ("[" + ",".join(declared) + "]" if declared else "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install into an empty venv and test.")
    parser.add_argument("--keep", action="store_true", help="Keep the environment.")
    options = parser.parse_args(argv)
    directory = Path(tempfile.mkdtemp(prefix="specima-venv-"))
    environment = directory / "venv"
    try:
        print(f"creating {environment}", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True)
        on_windows = os.name == "nt"
        python = environment / ("Scripts/python.exe" if on_windows else "bin/python")
        print(f"installing {install_target()}", flush=True)
        subprocess.run(
            [str(python), "-m", "pip", "install", "--quiet", install_target()], check=True
        )
        print("running the suite in the empty environment", flush=True)
        completed = subprocess.run([str(python), "-m", "pytest", "-q"], cwd=ROOT, check=False)
        return completed.returncode
    finally:
        if options.keep:
            print(f"kept {environment}")
        else:
            shutil.rmtree(directory, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
