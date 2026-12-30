"""Audit the dependencies that ship with the package, and nothing else.

`pip-audit` run against the development environment reports the tools too: the
linters, the test runner, and the audit tool's own dependencies. A CVE in one of
those is a problem for this repository's contributors, not for anyone who installs
specima, and a fix for it can sit behind a Python version this package still
supports. So the audit reads the runtime set out of `pyproject.toml` - the same
list that goes into the wheel - writes it to a requirements file and asks pip-audit
about that. A finding there is a finding in the product, and it is fixed or
skipped with a reason beside it, never ignored.

A development-only package with an open advisory is recorded by name and CVE in
`SECURITY.md`; it does not appear here, because it never reaches a user.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
RUNTIME_HEADING = "dependencies = ["


class NoRuntimeDependencies(Exception):
    """The project declares no runtime dependencies, so there is nothing to audit."""


def runtime_requirements(pyproject: Path = PYPROJECT) -> list[str]:
    """The requirement strings under `[project] dependencies`, in file order."""
    text = pyproject.read_text(encoding="utf-8")
    start = text.find(RUNTIME_HEADING)
    if start == -1:
        raise NoRuntimeDependencies(f"{pyproject} has no [project] dependencies block")
    body = text[start + len(RUNTIME_HEADING) :]
    end = body.find("]")
    if end == -1:
        raise NoRuntimeDependencies(f"{pyproject} has an unclosed dependencies block")
    requirements = []
    for line in body[:end].splitlines():
        requirement = line.strip().rstrip(",").strip().strip('"').strip("'")
        if requirement and not requirement.startswith("#"):
            requirements.append(requirement)
    if not requirements:
        raise NoRuntimeDependencies(f"{pyproject} declares an empty dependency set")
    return requirements


def audit_command(requirements: Path) -> list[str]:
    """The pip-audit invocation for one requirements file.

    `--strict` makes an unauditable dependency a failure: a package the advisory
    database does not know is a package nobody has checked, which is the same
    problem as a vulnerable one.
    """
    return [
        sys.executable,
        "-m",
        "pip_audit",
        "-r",
        str(requirements),
        "--strict",
        "--progress-spinner",
        "off",
    ]


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments:
        print("usage: audit_runtime.py", file=sys.stderr)
        return 2
    try:
        requirements = runtime_requirements()
    except NoRuntimeDependencies as missing:
        print(f"refused: {missing}", file=sys.stderr)
        return 2
    print("auditing the runtime set: " + ", ".join(requirements), flush=True)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as handle:
        handle.write("\n".join(requirements) + "\n")
        path = Path(handle.name)
    try:
        completed = subprocess.run(audit_command(path), cwd=ROOT, check=False)
    finally:
        path.unlink(missing_ok=True)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
