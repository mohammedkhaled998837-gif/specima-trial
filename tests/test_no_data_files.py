"""A repository is code, tests and documents; a database is none of those.

A SQLite file was committed once with no extension (a file named `1`), so no ignore
rule caught it and nothing in the suite noticed: it sat in the root, 462 KB of rows,
and shipped with every clone. This test reads what git tracks and refuses the shapes
data takes - a database, a log, a bundle, an export - so the next one is caught by the
suite rather than by a reviewer.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SQLITE_HEADER = b"SQLite format 3\x00"
DATA_SUFFIXES = (
    ".db",
    ".sqlite",
    ".sqlite3",
    ".jsonl",
    ".log",
    ".bundle",
    ".csv",
    ".parquet",
    ".xlsx",
)


def _tracked() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return [name for name in listed.stdout.splitlines() if name]


def test_no_tracked_file_is_a_database() -> None:
    databases = [
        name
        for name in _tracked()
        if (ROOT / name).is_file() and (ROOT / name).read_bytes()[:16] == SQLITE_HEADER
    ]
    assert databases == [], f"a database is committed: {databases}"


@pytest.mark.parametrize("suffix", DATA_SUFFIXES)
def test_no_tracked_file_has_a_data_extension(suffix: str) -> None:
    tracked = [name for name in _tracked() if name.endswith(suffix)]
    assert tracked == [], f"a {suffix} file is committed: {tracked}"
