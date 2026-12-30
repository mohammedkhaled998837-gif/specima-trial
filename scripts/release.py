#!/usr/bin/env python3
"""Create a release tag, but only on a tree that deserves one.

The rule this enforces is the one that was broken by hand: a tag is a claim that
this commit passed its gates, and a tag created on a red tree is a false claim
that cannot be taken back (a tag is never moved, deleted or recreated here).

So the script runs the gates itself - the full test suite, the lint, the format
check and the strict type check - verifies that the package version equals the
newest released heading in the CHANGELOG, requires a clean working tree, refuses
to touch a tag that already exists, and only then creates the annotated tag.

    python scripts/release.py --version 0.6.0 --message-file /tmp/notes.md
    python scripts/release.py --version 0.6.0 --dry-run     # gates only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
PACKAGE = ROOT / "src" / "specima" / "__init__.py"
RELEASE_HEADING = re.compile(r"^## \[(?P<version>\d+\.\d+\.\d+)\]", re.MULTILINE)
VERSION_LINE = re.compile(r'^__version__ = "(?P<version>\d+\.\d+\.\d+)"', re.MULTILINE)

# The local gates: everything that runs on a machine with the repository and no
# network. The CI workflow runs the same list, so a tag cannot land while the push
# would be red. The coverage floor is not repeated here - it lives in
# pyproject.toml under [tool.coverage.report] and pytest-cov reads it, so there is
# one number and both places obey it.
#
# The CI-only gates are deliberately absent: the dependency audit needs the
# advisory database and the wheel smoke test needs a clean install, and the
# machine that tags a release has neither. They block the push, not the tag;
# CONTRIBUTING.md names them. tests/test_release_script.py checks the split.
GATES: tuple[tuple[str, ...], ...] = (
    (sys.executable, "-m", "pytest", "-q", "--cov=specima", "--cov-report=term-missing"),
    (sys.executable, "-m", "ruff", "check", "src", "tests"),
    (sys.executable, "-m", "ruff", "format", "--check", "src", "tests"),
    (sys.executable, "-m", "mypy", "--strict", "src", "tests"),
    (sys.executable, "-m", "ruff", "check", "--select", "S", "src"),
    (sys.executable, str(Path("scripts") / "venv_gate.py")),
    (
        sys.executable,
        str(Path("scripts") / "duplication.py"),
        "src",
        "--block-ceiling",
        "2",
        "--sibling-ceiling",
        "4",
    ),
)


class ReleaseRefusedError(Exception):
    """A gate said no, or the tree is not in a state that can be tagged."""


def newest_release(changelog: Path = CHANGELOG) -> str:
    """The newest version with a released heading, which is the one being shipped."""
    headings = RELEASE_HEADING.findall(changelog.read_text(encoding="utf-8"))
    if not headings:
        raise ReleaseRefusedError("the changelog has no released version")
    return headings[0]


def package_version(package: Path = PACKAGE) -> str:
    match = VERSION_LINE.search(package.read_text(encoding="utf-8"))
    if match is None:
        raise ReleaseRefusedError("the package does not declare a version")
    return match.group("version")


def check_version(version: str) -> None:
    """The tag, the package and the changelog must name the same release."""
    declared = package_version()
    released = newest_release()
    if version != declared:
        raise ReleaseRefusedError(f"the package says {declared}, not {version}")
    if version != released:
        raise ReleaseRefusedError(f"the changelog's newest release is {released}, not {version}")


def check_clean_tree() -> None:
    """Refuse to tag a tree that has anything uncommitted.

    ``git status`` decides this by comparing the stat data it cached, so a stale
    cache can call a changed file clean and a tag then lands on work nobody
    committed. The two diffs compare content instead: ``update-index --refresh``
    repairs the cache first, and each diff exits non-zero when it finds a
    difference. Untracked files never appear in a diff, so they are asked for
    separately.
    """
    subprocess.run(
        ["git", "update-index", "--refresh"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if _git_exit("diff", "--quiet") != 0:
        raise ReleaseRefusedError(
            "the working tree has uncommitted changes:\n" + _git("diff", "--stat")
        )
    if _git_exit("diff", "--cached", "--quiet") != 0:
        raise ReleaseRefusedError(
            "the index has staged changes:\n" + _git("diff", "--cached", "--stat")
        )
    untracked = _git("ls-files", "--others", "--exclude-standard").strip()
    if untracked:
        raise ReleaseRefusedError("the working tree has untracked files:\n" + untracked)


def check_tag_is_new(version: str) -> None:
    existing = _git("tag", "--list", f"v{version}")
    if existing.strip():
        raise ReleaseRefusedError(f"tag v{version} already exists and is never moved or recreated")


RECORD_NAME = "specima-gates.json"
RECORD_MAX_AGE = timedelta(minutes=30)
SHARDS = 4


def record_path() -> Path:
    """Where the gate record lives: inside .git, beside the repository's own state."""
    return ROOT / ".git" / RECORD_NAME


def gate_names() -> list[str]:
    """The gates in the order they run. The record stores exactly these names."""
    return [name for name, _ in _gate_plan()]


def _name_for(command: tuple[str, ...]) -> str:
    if "venv_gate.py" in " ".join(command):
        return "clean-venv"
    if "duplication.py" in " ".join(command):
        return "duplication"
    if "pytest" in command:
        return "tests"
    if "mypy" in command:
        return "mypy"
    if "ruff" in command and "format" in command:
        return "format"
    if "ruff" in command and "S" in command:
        return "security"
    if "ruff" in command:
        return "lint"
    return " ".join(command)


def _gate_plan() -> list[tuple[str, tuple[str, ...]]]:
    return [(_name_for(command), command) for command in GATES]


def shards_of(count: int = SHARDS) -> list[list[str]]:
    """The test files split into shards, so no single call runs the whole suite.

    The tests are the same tests and the coverage floor is the same floor; only the
    wall clock per call changes. Sharding by file keeps each test's own state intact
    (no test is split across calls) and the coverage is appended across the shards.
    """
    files = sorted(str(path.relative_to(ROOT)) for path in (ROOT / "tests").glob("test_*.py"))
    if not files:
        raise ReleaseRefusedError("the tests directory has no test files")
    return [files[index::count] for index in range(count) if files[index::count]]


def _run(command: list[str] | tuple[str, ...]) -> int:
    return subprocess.run(command, cwd=ROOT, check=False).returncode


def run_tests_in_shards() -> int:
    """Run the suite a shard at a time, then ask coverage for the floor once.

    ``--cov-append`` accumulates each shard's coverage into one file, so the floor is
    measured over the whole suite rather than over one shard, and ``coverage report``
    reads ``fail_under`` from pyproject.toml - the same number pytest-cov would have
    used in a single call.
    """
    _run([sys.executable, "-m", "coverage", "erase"])
    for shard in shards_of():
        code = _run(
            [
                sys.executable,
                "-m",
                "coverage",
                "run",
                "--append",
                "-m",
                "pytest",
                "-q",
                *shard,
            ]
        )
        if code != 0:
            return code
    return _run([sys.executable, "-m", "coverage", "report"])


def run_gates() -> dict[str, int]:
    """Run every local gate and return what each one answered."""
    results: dict[str, int] = {}
    for name, command in _gate_plan():
        code = run_tests_in_shards() if name == "tests" else _run(command)
        results[name] = code
        if code != 0:
            raise ReleaseRefusedError("gate failed: " + name)
    return results


def _digest(record: dict[str, object]) -> str:
    canonical = json.dumps(
        {key: value for key, value in record.items() if key != "digest"}, sort_keys=True
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def write_record(results: dict[str, int]) -> Path:
    """Write the gate record: which commit, which gates, what each one answered."""
    record: dict[str, object] = {
        "head": _git("rev-parse", "HEAD").strip(),
        "gates": gate_names(),
        "results": results,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    record["digest"] = _digest(record)
    path = record_path()
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def check_record() -> dict[str, object]:
    """Read the gate record and refuse it unless it is about this commit and these gates.

    A record is evidence for one commit: the same gates, run here, recently, on the
    commit that is about to be tagged. Anything else is a record for something else.
    """
    path = record_path()
    if not path.exists():
        raise ReleaseRefusedError(
            "no gate record: run `scripts/release.py --version X --gates-only` first"
        )
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as broken:
        raise ReleaseRefusedError("the gate record is not readable") from broken
    if not isinstance(record, dict):
        raise ReleaseRefusedError("the gate record is not an object")
    if record.get("digest") != _digest(record):
        raise ReleaseRefusedError("the gate record has been edited since it was written")
    head = _git("rev-parse", "HEAD").strip()
    if record.get("head") != head:
        raise ReleaseRefusedError(f"the gate record is for {record.get('head')}, HEAD is {head}")
    if record.get("gates") != gate_names():
        raise ReleaseRefusedError("the gate record is for a different list of gates")
    results = record.get("results")
    if not isinstance(results, dict) or any(code != 0 for code in results.values()):
        raise ReleaseRefusedError("the gate record contains a gate that failed")
    finished = record.get("finished_at")
    if not isinstance(finished, str):
        raise ReleaseRefusedError("the gate record has no finish time")
    age = datetime.now(timezone.utc) - datetime.fromisoformat(finished)
    if age > RECORD_MAX_AGE:
        raise ReleaseRefusedError(
            f"the gate record is {int(age.total_seconds() // 60)} minutes old; run the gates again"
        )
    return record


def tag(version: str, message: str) -> None:
    subprocess.run(
        ["git", "tag", "-a", f"v{version}", "-F", "-"],
        cwd=ROOT,
        input=message,
        text=True,
        check=True,
    )


def write_bundle(version: str) -> Path:
    """Write the whole history, tags included, to /tmp as one bundle.

    A measurement that needs the repository's history cannot be given a working
    copy: the copy has the files and not the commits. The bundle carries both, and
    it is written after the tag so the tag is inside it.
    """
    bundle = Path("/tmp") / f"{ROOT.name}-{version}.bundle"
    subprocess.run(
        ["git", "bundle", "create", str(bundle), "--all"], cwd=ROOT, check=True, capture_output=True
    )
    return bundle


def _git_exit(*arguments: str) -> int:
    """Run git and return its status without raising on a non-zero one."""
    return subprocess.run(
        ["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=False
    ).returncode


def _git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tag a release that passed its gates.")
    parser.add_argument("--version", required=True, help="Version to tag, e.g. 0.6.0.")
    parser.add_argument("--message-file", type=Path, default=None, help="Annotated tag body.")
    parser.add_argument("--dry-run", action="store_true", help="Run every check, create no tag.")
    parser.add_argument(
        "--gates-only",
        action="store_true",
        help="Run the gates, record them, and stop before tagging.",
    )
    parser.add_argument(
        "--reuse-gates",
        action="store_true",
        help="Tag using a gate record for this exact commit instead of running them again.",
    )
    options = parser.parse_args(argv)
    try:
        check_clean_tree()
        check_version(options.version)
        if options.gates_only:
            results = run_gates()
            path = write_record(results)
            print(f"gates recorded for {_git('rev-parse', 'HEAD').strip()[:12]} at {path}")
            return 0
        check_tag_is_new(options.version)
        if options.reuse_gates:
            record = check_record()
            print(f"reusing the gate record for {str(record.get('head'))[:12]}")
        else:
            write_record(run_gates())
        message = (
            options.message_file.read_text(encoding="utf-8")
            if options.message_file is not None
            else f"Specima {options.version}\n"
        )
        if not options.dry_run:
            tag(options.version, message)
            bundle = write_bundle(options.version)
            print(f"bundle {bundle}")
    except ReleaseRefusedError as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    print(f"{'would tag' if options.dry_run else 'tagged'} v{options.version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
