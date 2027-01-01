"""The release script refuses a tag that the tree has not earned.

These tests import the script from its path, because it is a tool rather than
part of the package: what matters is the three refusals it makes before it tags.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
assert SPEC is not None
assert SPEC.loader is not None
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_the_newest_release_is_the_first_heading(tmp_path: Path) -> None:
    changelog = _write(
        tmp_path / "CHANGELOG.md",
        "# Changelog\n\n## [Unreleased]\n\nNothing yet.\n\n"
        "## [0.6.0] - 2026-12-27\n\n### Added\n\n- a thing\n\n"
        "## [0.5.0] - 2026-12-27\n\n### Added\n\n- an older thing\n",
    )
    assert release.newest_release(changelog) == "0.6.0"


def test_a_changelog_with_no_release_is_refused(tmp_path: Path) -> None:
    changelog = _write(tmp_path / "CHANGELOG.md", "# Changelog\n\n## [Unreleased]\n")
    with pytest.raises(release.ReleaseRefusedError, match="no released version"):
        release.newest_release(changelog)


def test_the_package_version_is_read_from_one_place(tmp_path: Path) -> None:
    package = _write(tmp_path / "__init__.py", '"""Specima."""\n\n__version__ = "0.6.0"\n')
    assert release.package_version(package) == "0.6.0"


def test_a_version_that_the_package_does_not_declare_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(release, "package_version", lambda: "0.6.0")
    monkeypatch.setattr(release, "newest_release", lambda: "0.6.0")
    with pytest.raises(release.ReleaseRefusedError, match=r"the package says 0\.6\.0"):
        release.check_version("0.7.0")


def test_a_version_the_changelog_has_not_released_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(release, "package_version", lambda: "0.7.0")
    monkeypatch.setattr(release, "newest_release", lambda: "0.6.0")
    with pytest.raises(release.ReleaseRefusedError, match=r"newest release is 0\.6\.0"):
        release.check_version("0.7.0")


def test_a_dirty_tree_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(release, "_git", lambda *_arguments: " src/specima/clock.py | 2 +-\n")
    monkeypatch.setattr(
        release,
        "_git_exit",
        lambda *arguments: 1 if arguments == ("diff", "--quiet") else 0,
    )
    with pytest.raises(release.ReleaseRefusedError, match="uncommitted changes"):
        release.check_clean_tree()


def test_an_existing_tag_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(release, "_git", lambda *_arguments: "v0.6.0\n")
    with pytest.raises(release.ReleaseRefusedError, match="already exists"):
        release.check_tag_is_new("0.6.0")


def test_a_failing_gate_stops_the_release(monkeypatch: pytest.MonkeyPatch) -> None:
    class Result:
        returncode = 1

    monkeypatch.setattr(release.subprocess, "run", lambda *_args, **_kwargs: Result())
    with pytest.raises(release.ReleaseRefusedError, match="gate failed"):
        release.run_gates()


def test_a_dry_run_creates_no_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(release, "check_clean_tree", lambda: None)
    monkeypatch.setattr(release, "check_version", lambda _version: None)
    monkeypatch.setattr(release, "check_tag_is_new", lambda _version: None)
    monkeypatch.setattr(release, "run_gates", lambda: None)
    tagged: list[str] = []
    monkeypatch.setattr(release, "tag", lambda version, _message: tagged.append(version))
    assert release.main(["--version", "0.6.0", "--dry-run"]) == 0
    assert tagged == []


def test_a_refusal_exits_non_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse() -> None:
        raise release.ReleaseRefusedError("the tree is not ready")

    monkeypatch.setattr(release, "check_clean_tree", refuse)
    assert release.main(["--version", "0.6.0"]) == 1


def _git_in(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "Release Test",
            "GIT_AUTHOR_EMAIL": "release@example.invalid",
            "GIT_COMMITTER_NAME": "Release Test",
            "GIT_COMMITTER_EMAIL": "release@example.invalid",
        },
    )
    return completed.stdout


def test_the_guard_does_not_trust_status_when_it_says_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tree git status calls clean but a content diff calls changed is refused.

    This is the stale-stat-cache shape: status answers from cached stat data and
    says nothing changed, while the content differs. The guard must follow the
    diff, so it is fed exactly that combination - status-shaped output that is
    empty, and a non-zero `git diff --quiet` - and must still refuse. A real
    cache cannot be built in a test (git also compares ctime and inode, which a
    test cannot rewind), so the mechanism is proven here and the real repository
    cases are covered below.
    """
    repository = tmp_path / "repo"
    repository.mkdir()
    _git_in(repository, "init", "--quiet")
    tracked = repository / "clock.py"
    tracked.write_text("TIMEOUT = 30\n", encoding="utf-8")
    _git_in(repository, "add", "clock.py")
    _git_in(repository, "commit", "--quiet", "-m", "add clock")
    stat = tracked.stat()
    tracked.write_text("TIMEOUT = 99\n", encoding="utf-8")
    os.utime(tracked, (stat.st_atime, stat.st_mtime))
    assert tracked.stat().st_size == stat.st_size

    monkeypatch.setattr(release, "ROOT", repository)
    monkeypatch.setattr(
        release, "_git", lambda *arguments: "" if arguments[0] != "diff" else " 1 file changed"
    )
    monkeypatch.setattr(
        release,
        "_git_exit",
        lambda *arguments: 1 if arguments == ("diff", "--quiet") else 0,
    )
    with pytest.raises(release.ReleaseRefusedError, match="uncommitted changes"):
        release.check_clean_tree()


def test_a_changed_file_is_refused_in_a_real_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    _git_in(repository, "init", "--quiet")
    tracked = repository / "clock.py"
    tracked.write_text("TIMEOUT = 30\n", encoding="utf-8")
    _git_in(repository, "add", "clock.py")
    _git_in(repository, "commit", "--quiet", "-m", "add clock")
    tracked.write_text("TIMEOUT = 45\n", encoding="utf-8")
    monkeypatch.setattr(release, "ROOT", repository)
    with pytest.raises(release.ReleaseRefusedError, match="uncommitted changes"):
        release.check_clean_tree()


def test_the_guard_accepts_a_tree_with_nothing_to_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    _git_in(repository, "init", "--quiet")
    (repository / "clock.py").write_text("TIMEOUT = 30\n", encoding="utf-8")
    _git_in(repository, "add", "clock.py")
    _git_in(repository, "commit", "--quiet", "-m", "add clock")
    monkeypatch.setattr(release, "ROOT", repository)
    release.check_clean_tree()


def test_an_untracked_file_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    _git_in(repository, "init", "--quiet")
    (repository / "clock.py").write_text("TIMEOUT = 30\n", encoding="utf-8")
    _git_in(repository, "add", "clock.py")
    _git_in(repository, "commit", "--quiet", "-m", "add clock")
    (repository / "notes.txt").write_text("half a thought\n", encoding="utf-8")
    monkeypatch.setattr(release, "ROOT", repository)
    with pytest.raises(release.ReleaseRefusedError, match="untracked"):
        release.check_clean_tree()


def test_a_staged_change_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    _git_in(repository, "init", "--quiet")
    tracked = repository / "clock.py"
    tracked.write_text("TIMEOUT = 30\n", encoding="utf-8")
    _git_in(repository, "add", "clock.py")
    _git_in(repository, "commit", "--quiet", "-m", "add clock")
    tracked.write_text("TIMEOUT = 45\n", encoding="utf-8")
    _git_in(repository, "add", "clock.py")
    monkeypatch.setattr(release, "ROOT", repository)
    with pytest.raises(release.ReleaseRefusedError, match="staged changes"):
        release.check_clean_tree()


# The gates a change has to pass come in two kinds, and the repository is only
# consistent while each one is declared in one place: a local gate blocks the tag
# and the push, a CI-only gate blocks the push alone. The tables below are that
# declaration on the test side; ci.yml is the other side, and a step that appears
# there without a row here fails the first test below.
CI = ROOT / ".github" / "workflows" / "ci.yml"

LOCAL_STEPS: dict[str, tuple[str, ...]] = {
    "Lint": ("ruff", "check", "src", "tests"),
    "Format check": ("ruff", "format", "--check", "src", "tests"),
    "Type check": ("mypy", "--strict", "src", "tests"),
    "Security rules": ("ruff", "check", "--select", "S", "src"),
    "Tests with coverage": ("pytest",),
    "Clean-venv install": ("scripts/venv_gate.py",),
    "Duplication gate": ("scripts/duplication.py",),
}
CI_ONLY_STEPS: dict[str, tuple[str, ...]] = {
    "pip-audit over the runtime dependencies": ("audit_runtime.py",),
}
# Steps that are allowed to be red. Empty on purpose: a step that reports and
# never blocks is a number nobody acts on, so duplication moved into the gates.
RED_BY_DECISION: dict[str, str] = {}
SETUP_STEPS = frozenset({"Set up Python", "Install uv", "Install from the lockfile"})


def _named_steps() -> dict[str, list[str]]:
    """Every named step in ci.yml with the non-blank lines under it."""
    steps: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in CI.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("- name:"):
            current = []
            steps[stripped.split(":", 1)[1].strip()] = current
        elif current is not None and stripped:
            current.append(stripped)
    return steps


def _release_gates() -> list[tuple[str, ...]]:
    return [tuple(str(part).replace("\\", "/") for part in command) for command in release.GATES]


def _runs(haystack: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    return any(
        haystack[start : start + len(needle)] == needle
        for start in range(len(haystack) - len(needle) + 1)
    )


def test_every_named_ci_step_is_classified() -> None:
    expected = set(LOCAL_STEPS) | set(CI_ONLY_STEPS) | set(RED_BY_DECISION) | SETUP_STEPS
    assert set(_named_steps()) == expected


@pytest.mark.parametrize(("name", "command"), sorted(LOCAL_STEPS.items()))
def test_a_local_gate_holds_up_the_tag_and_the_push(name: str, command: tuple[str, ...]) -> None:
    assert name in _named_steps()
    assert any(_runs(gate, command) for gate in _release_gates()), (
        f"ci.yml blocks the push on {name} and release.py does not run it: {command}"
    )


@pytest.mark.parametrize(("name", "command"), sorted(CI_ONLY_STEPS.items()))
def test_a_ci_only_gate_does_not_hold_up_the_tag(name: str, command: tuple[str, ...]) -> None:
    assert name in _named_steps()
    assert not any(_runs(gate, command) for gate in _release_gates()), (
        f"{name} needs the network or a container and cannot gate the tag: {command}"
    )


@pytest.mark.parametrize(("name", "command"), sorted(CI_ONLY_STEPS.items()))
def test_a_ci_only_gate_is_named_as_one_in_the_contributing_guide(
    name: str, command: tuple[str, ...]
) -> None:
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "CI-only gates" in guide
    assert command[-1] in guide, f"{name} runs only in CI and the guide does not say so"


def test_the_only_non_blocking_step_is_the_one_that_was_recorded() -> None:
    steps = _named_steps()
    non_blocking = {name for name, body in steps.items() if "continue-on-error: true" in body}
    assert non_blocking == set(RED_BY_DECISION), (
        "a step is non-blocking without a recorded reason: "
        f"{sorted(non_blocking - set(RED_BY_DECISION))}"
    )


def test_the_coverage_floor_is_stated_in_one_place() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    ci = CI.read_text(encoding="utf-8")
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "fail_under" in pyproject
    assert "--cov-fail-under" not in ci
    assert "--cov-fail-under" not in guide
    assert not any("--cov-fail-under" in " ".join(gate) for gate in _release_gates())
    coverage_gate = [gate for gate in _release_gates() if "--cov=specima" in gate]
    assert len(coverage_gate) == 1, "the release gate must measure coverage to obey the floor"


def test_the_bundle_is_written_after_the_tag_and_carries_every_ref(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The measurement needs the history, so the release writes a bundle of it."""
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: object) -> object:
        calls.append(command)
        (tmp_path / "specima-1.1.0.bundle").write_bytes(b"bundle")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(release.subprocess, "run", fake_run)
    monkeypatch.setattr(release, "ROOT", tmp_path)
    written = release.write_bundle("1.1.0")
    assert written.name == f"{tmp_path.name}-1.1.0.bundle"
    assert calls[0][:3] == ["git", "bundle", "create"]
    assert calls[0][-1] == "--all"


# -- the gate record: evidence for one commit, and only that commit ---------


def _record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, head: str = "abc123") -> None:
    """Point the record at a temporary .git and write one for `head`."""
    (tmp_path / ".git").mkdir(exist_ok=True)
    monkeypatch.setattr(release, "ROOT", tmp_path)
    monkeypatch.setattr(release, "_git", lambda *_arguments: head + "\n")
    release.write_record({"lint": 0, "tests": 0})


def test_a_record_is_written_for_the_commit_that_ran_the_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record(tmp_path, monkeypatch)
    written = json.loads((tmp_path / ".git" / release.RECORD_NAME).read_text())
    assert written["head"] == "abc123"
    assert written["gates"] == release.gate_names()
    assert written["results"] == {"lint": 0, "tests": 0}
    assert written["digest"] == release._digest(written)


def test_a_record_for_another_commit_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record(tmp_path, monkeypatch, head="abc123")
    monkeypatch.setattr(release, "_git", lambda *_arguments: "def456\n")
    with pytest.raises(release.ReleaseRefusedError, match="is for abc123, HEAD is def456"):
        release.check_record()


def test_a_record_whose_gates_changed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record(tmp_path, monkeypatch)
    path = tmp_path / ".git" / release.RECORD_NAME
    record = json.loads(path.read_text())
    record["gates"] = record["gates"][:-1]
    record["digest"] = release._digest(record)
    path.write_text(json.dumps(record))
    with pytest.raises(release.ReleaseRefusedError, match="different list of gates"):
        release.check_record()


def test_a_record_that_was_edited_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record(tmp_path, monkeypatch)
    path = tmp_path / ".git" / release.RECORD_NAME
    record = json.loads(path.read_text())
    record["results"]["lint"] = 0
    record["head"] = "abc123"
    record["results"] = {"lint": 0}
    path.write_text(json.dumps(record))
    with pytest.raises(release.ReleaseRefusedError, match="edited"):
        release.check_record()


def test_a_record_that_says_a_gate_failed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record(tmp_path, monkeypatch)
    path = tmp_path / ".git" / release.RECORD_NAME
    record = json.loads(path.read_text())
    record["results"]["lint"] = 1
    record["digest"] = release._digest(record)
    path.write_text(json.dumps(record))
    with pytest.raises(release.ReleaseRefusedError, match="a gate that failed"):
        release.check_record()


def test_a_stale_record_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _record(tmp_path, monkeypatch)
    path = tmp_path / ".git" / release.RECORD_NAME
    record = json.loads(path.read_text())
    record["finished_at"] = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat()
    record["digest"] = release._digest(record)
    path.write_text(json.dumps(record))
    with pytest.raises(release.ReleaseRefusedError, match="minutes old"):
        release.check_record()


def test_a_missing_record_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(release, "ROOT", tmp_path)
    with pytest.raises(release.ReleaseRefusedError, match="no gate record"):
        release.check_record()


def test_the_gates_only_phase_records_and_creates_no_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(release, "ROOT", tmp_path)
    monkeypatch.setattr(release, "check_clean_tree", lambda: None)
    monkeypatch.setattr(release, "check_version", lambda _version: None)
    monkeypatch.setattr(release, "run_gates", lambda: {"lint": 0})
    monkeypatch.setattr(release, "_git", lambda *_arguments: "abc123\n")
    tagged: list[str] = []
    monkeypatch.setattr(release, "tag", lambda version, _message: tagged.append(version))
    assert release.main(["--version", "1.0.0", "--gates-only"]) == 0
    assert tagged == []
    assert (tmp_path / ".git" / release.RECORD_NAME).exists()


def test_reusing_a_record_tags_only_when_it_is_this_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _record(tmp_path, monkeypatch)
    monkeypatch.setattr(release, "check_clean_tree", lambda: None)
    monkeypatch.setattr(release, "check_version", lambda _version: None)
    monkeypatch.setattr(release, "check_tag_is_new", lambda _version: None)
    tagged: list[str] = []
    monkeypatch.setattr(release, "tag", lambda version, _message: tagged.append(version))
    monkeypatch.setattr(release, "write_bundle", lambda _version: tmp_path / "b.bundle")
    assert release.main(["--version", "1.0.0", "--reuse-gates"]) == 0
    assert tagged == ["1.0.0"]
    # and the same record is refused once HEAD has moved
    monkeypatch.setattr(release, "_git", lambda *_arguments: "def456\n")
    with pytest.raises(release.ReleaseRefusedError):
        release.check_record()


def test_the_suite_runs_in_shards_and_the_floor_is_read_from_one_place() -> None:
    shards = release.shards_of(4)
    assert len(shards) == 4
    assert sorted(name for shard in shards for name in shard) == sorted(
        str(path.relative_to(release.ROOT)) for path in (release.ROOT / "tests").glob("test_*.py")
    )
    assert "--cov-fail-under" not in release.ROOT.joinpath("pyproject.toml").read_text()


def test_the_duplication_gate_carries_its_ceilings() -> None:
    """A gate without the numbers is a script run for its output."""
    gates = [gate for gate in _release_gates() if any("duplication.py" in part for part in gate)]
    assert len(gates) == 1, "the duplication gate must run once, with its ceilings"
    gate = gates[0]
    assert "--block-ceiling" in gate
    assert gate[gate.index("--block-ceiling") + 1] == "2"
    assert "--sibling-ceiling" in gate
    assert gate[gate.index("--sibling-ceiling") + 1] == "4"


def test_the_duplication_gate_does_not_gate_the_line_percentage() -> None:
    """The line measure is reported, not gated: a uniform command layer is not a copy."""
    gates = [gate for gate in _release_gates() if any("duplication.py" in part for part in gate)]
    assert "--ceiling" not in gates[0]


def test_the_contributing_guide_lists_the_duplication_gate() -> None:
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "scripts/duplication.py" in guide
    assert "--block-ceiling 2" in guide
