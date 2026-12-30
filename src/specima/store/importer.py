"""Bulk sample registration from a delimited file.

A client sends a manifest of what a courier is carrying; the counter registers
it in one pass instead of typing each row. The import is one transaction with a
savepoint per row: a bad row is rolled back on its own and reported, the good
rows land, and the command answers "partial" rather than pretending everything
worked.

The file is a header row plus records, with these columns (any order, extra
columns ignored): ``client``, ``code``, ``matrix``, ``collected_at``, and
optionally ``site`` and ``notes``.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from specima.errors import HireboundError, InputError
from specima.store.base import Database
from specima.store.clients import ClientRepository
from specima.store.samples import MATRICES, SampleRepository

REQUIRED_COLUMNS = ("client", "code", "matrix", "collected_at")


@dataclass(slots=True)
class ImportSummary:
    """What the import managed and what it refused."""

    imported: list[str] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.failed

    def as_dict(self) -> dict[str, Any]:
        return {
            "imported": len(self.imported),
            "failed": len(self.failed),
            "complete": self.complete,
            "failures": self.failed,
        }


def read_rows(text: str, required: tuple[str, ...]) -> csv.DictReader[str]:
    """Parse a delimited file and insist on the columns the import needs.

    Both imports read the same shape of file, so the header check lives here
    once: a missing column is unusable input, not a row that failed.
    """
    # A spreadsheet saved as CSV begins with a UTF-8 byte-order mark, which would
    # otherwise be read as part of the first column's name and turn a valid manifest
    # into one missing its first column.
    reader: csv.DictReader[str] = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    header = [name.strip().lower() for name in (reader.fieldnames or [])]
    missing = [column for column in required if column not in header]
    if missing:
        raise InputError("the file is missing required columns", missing=missing, found=header)
    reader.fieldnames = header
    return reader


def run_rows(
    database: Database,
    reader: csv.DictReader[str],
    *,
    label: Callable[[dict[str, str]], str],
    handle: Callable[[dict[str, str]], str],
) -> ImportSummary:
    """Run one savepoint per row, keeping the good rows and naming the bad ones.

    Only the package's own errors are a bad row. A programming error - a name that
    does not exist, a value of the wrong type - is a defect in the importer, and
    turning it into "line 4: bad row" would hide it in a report nobody reads twice.
    """
    summary = ImportSummary()
    for line_number, row in enumerate(reader, start=2):
        try:
            with database.transaction():
                imported = handle(row)
            summary.imported.append(imported)
        except HireboundError as error:  # one unusable row must not stop the rest
            summary.failed.append({"line": line_number, "code": label(row), "reason": str(error)})
    return summary


def import_samples(database: Database, *, actor: str, text: str) -> ImportSummary:
    """Register every valid row, reporting the rows that could not be used."""
    samples = SampleRepository(database)
    clients = ClientRepository(database)

    def handle(row: dict[str, str]) -> str:
        client = clients.by_code((row.get("client") or "").strip().upper())
        if client is None:
            raise InputError("unknown client code", client=row.get("client"))
        matrix = (row.get("matrix") or "").strip().lower()
        if matrix not in MATRICES:
            raise InputError("unknown matrix", matrix=matrix, known=list(MATRICES))
        sample = samples.register(
            actor=actor,
            client_id=client.id,
            code=(row.get("code") or "").strip(),
            matrix=matrix,
            collected_at=(row.get("collected_at") or "").strip(),
            notes=(row.get("notes") or "").strip() or None,
        )
        return sample.code

    return run_rows(
        database,
        read_rows(text, REQUIRED_COLUMNS),
        label=lambda row: (row.get("code") or "").strip(),
        handle=handle,
    )
