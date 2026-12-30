"""The manifest importer reads the file a laboratory actually produces.

A spreadsheet saved as CSV begins with a UTF-8 byte-order mark, so the first column
name reads "\\ufeffclient" and the import refuses the file as missing a required
column. That is the commonest way a manifest reaches the laboratory, so it is the
case these tests pin.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.importer import import_samples, read_rows
from specima.store.migrations import apply_migrations

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    now = format_instant(START)
    handle.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (CLIENT, "NW-1", "Northline Water", now, now),
    )
    yield handle
    handle.close()


def test_a_manifest_saved_by_excel_is_read(database: Database) -> None:
    """The mark is not data: it is stripped before the header is read."""
    text = "\ufeffclient,code,matrix,collected_at\nNW-1,NW-0001,groundwater,2026-03-14T07:00:00Z\n"
    summary = import_samples(database, actor="nour", text=text)
    assert summary.complete is True
    assert summary.imported == ["NW-0001"]


def test_a_manifest_without_the_mark_is_read_the_same_way(database: Database) -> None:
    text = "client,code,matrix,collected_at\nNW-1,NW-0002,soil,2026-03-14T07:00:00Z\n"
    summary = import_samples(database, actor="nour", text=text)
    assert summary.complete is True
    assert summary.imported == ["NW-0002"]


def test_the_shared_reader_strips_the_mark_for_both_imports() -> None:
    """Both imports read through `read_rows`, so the mark is stripped once for both."""
    reader = read_rows(
        "\ufeffsample,analyte,value\nNW-0001,NO3,7.4\n", ("sample", "analyte", "value")
    )
    assert reader.fieldnames == ["sample", "analyte", "value"]
    assert list(reader) == [{"sample": "NW-0001", "analyte": "NO3", "value": "7.4"}]


def test_a_manifest_that_lists_the_same_code_twice_imports_it_once(database: Database) -> None:
    """The first row lands and the second is refused, with its line number.

    A client that sends the same code on two lines is a real manifest, not a corrupt
    one: the import takes the first and reports the second rather than failing the
    whole file.
    """
    text = (
        "client,code,matrix,collected_at\n"
        "NW-1,NW-0001,groundwater,2026-03-14T07:00:00Z\n"
        "NW-1,NW-0001,groundwater,2026-03-14T07:00:00Z\n"
    )
    summary = import_samples(database, actor="nour", text=text)
    assert summary.complete is False
    assert summary.imported == ["NW-0001"]
    assert [failure["line"] for failure in summary.failed] == [3]
