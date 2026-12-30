"""The dependency audit measures the package, not the tools around it.

`pip-audit` pointed at the development environment reports the linters, the test
runner and the audit tool's own dependencies, and an advisory in one of those is
not an advisory in what a user installs. These tests keep the audit on the runtime
set and keep the CI step pointed at it.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "audit_runtime", ROOT / "scripts" / "audit_runtime.py"
)
assert SPEC is not None
assert SPEC.loader is not None
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)

CI = ROOT / ".github" / "workflows" / "ci.yml"


def test_the_audited_set_is_the_runtime_set() -> None:
    requirements = audit.runtime_requirements()
    names = {requirement.split("=")[0].split(">")[0].split("<")[0] for requirement in requirements}
    assert names == {"click", "sentry-sdk", "structlog", "typing-extensions"}


@pytest.mark.parametrize("tool", ["pytest", "ruff", "mypy", "pip-audit", "filelock"])
def test_a_development_tool_is_not_in_the_audited_set(tool: str) -> None:
    assert all(tool not in requirement for requirement in audit.runtime_requirements())


def test_a_project_with_no_dependencies_is_refused(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "x"\ndependencies = []\n', encoding="utf-8")
    with pytest.raises(audit.NoRuntimeDependencies):
        audit.runtime_requirements(pyproject)


def test_a_project_with_no_block_at_all_is_refused(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "x"\n', encoding="utf-8")
    with pytest.raises(audit.NoRuntimeDependencies):
        audit.runtime_requirements(pyproject)


def test_the_audit_is_strict_about_a_package_nobody_can_check(tmp_path: Path) -> None:
    command = audit.audit_command(tmp_path / "requirements.txt")
    assert "--strict" in command
    assert command[command.index("-r") + 1].endswith("requirements.txt")


def test_the_ci_step_runs_this_script_and_not_a_bare_audit() -> None:
    ci = CI.read_text(encoding="utf-8")
    assert "scripts/audit_runtime.py" in ci
    assert "uv run pip-audit" not in ci


def test_the_tool_is_named_where_the_work_happens() -> None:
    """Moving the audit into a script must not hide which tool does it.

    The repository uses pip-audit; a reader looking for the dependency audit has to
    find the name, not a wrapper that could be anything.
    """
    assert "pip-audit over the runtime dependencies" in CI.read_text(encoding="utf-8")
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "pip-audit" in guide
    assert "Updating a dependency" in guide
    assert "pip-audit" in (ROOT / "SECURITY.md").read_text(encoding="utf-8")


def test_the_development_advisory_is_recorded_with_its_cve() -> None:
    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "filelock" in security
    assert "CVE-2026-144388" in security
    assert "scripts/audit_runtime.py" in security
