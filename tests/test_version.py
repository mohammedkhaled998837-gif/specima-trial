"""One version, in one place, and the CLI must print it.

The package version is the number `--version`, `doctor` and the release notes all
claim. A version that drifts from the changelog is a review finding on its own,
so the equality is a test rather than a habit.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from click.testing import CliRunner

from specima import __version__
from specima.cli.main import main

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
RELEASE_HEADING = re.compile(r"^## \[(?P<version>\d+\.\d+\.\d+)\]", re.MULTILINE)


def test_the_changelog_names_a_release() -> None:
    headings = RELEASE_HEADING.findall(CHANGELOG.read_text(encoding="utf-8"))
    assert headings, "the changelog must carry at least one released version"


def test_the_package_version_is_the_newest_changelog_release() -> None:
    released = RELEASE_HEADING.findall(CHANGELOG.read_text(encoding="utf-8"))
    assert __version__ == released[0], (
        f"the package says {__version__} but the changelog's newest release is {released[0]}"
    )


def test_the_packaging_reads_the_version_from_the_package() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = { attr = "specima.__version__" }' in pyproject, (
        "the version must have one source: the package attribute"
    )


def test_the_command_line_prints_the_package_version() -> None:
    result = CliRunner().invoke(main, ["--version"])
    assert result.exit_code == 0, result.output
    assert __version__ in result.output


def test_the_module_can_be_run_as_a_script() -> None:
    """`python -m specima.cli.main` must reach the same commands as the console script.

    The command groups are registered when the module is imported. Running it as
    `__main__` imports it a second time, so a registration block placed after the
    `if __name__` guard leaves the entry point with no commands at all.
    """
    environment = dict(os.environ)
    source = str(ROOT / "src")
    environment["PYTHONPATH"] = (
        source
        if not environment.get("PYTHONPATH")
        else f"{source}{os.pathsep}{environment['PYTHONPATH']}"
    )
    completed = subprocess.run(
        [sys.executable, "-m", "specima.cli.main", "--help"],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    assert completed.returncode == 0, completed.stderr
    assert "db" in completed.stdout
    assert "instrument" in completed.stdout
