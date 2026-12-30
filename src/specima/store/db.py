"""The database handle.

One process, one connection, one writer. Hirebound runs at a depot counter where
writes are short and rare, so the whole tool uses SQLite in WAL mode with
``BEGIN IMMEDIATE`` for every write: the lock is taken before the first read of
the transaction, which is what makes a check-then-write rule safe when a second
counter clerk is working at the same time.

Nested writes join the outer transaction through savepoints. A repository never
opens its own connection and never commits on its own: the CLI command owns the
transaction boundary, so a command either lands completely or not at all.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from specima.clock import Clock, format_instant
from specima.errors import StorageError

DATABASE_MODE = 0o600
BUSY_TIMEOUT_MS = 5000


@dataclass(slots=True)
class Database:
    """An open SQLite database with Hirebound's pragmas and transaction rules."""

    path: Path
    clock: Clock
    _connection: sqlite3.Connection | None = None
    _depth: int = 0

    def __init__(self, path: str | Path, clock: Clock) -> None:
        self.path = Path(path)
        self.clock = clock
        self._connection = None
        self._depth = 0

    # -- lifecycle ----------------------------------------------------------

    def open(self) -> Database:
        """Open (creating if needed) the database file and apply the pragmas."""
        if self._connection is not None:
            return self
        parent = self.path.parent
        if not parent.exists():
            raise StorageError("database directory does not exist", path=str(parent))
        creating = not self.path.exists()
        try:
            connection = sqlite3.connect(
                str(self.path), isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000
            )
        except sqlite3.Error as exc:
            raise StorageError("cannot open the database", path=str(self.path)) from exc
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        self._connection = connection
        if creating:
            self.path.chmod(DATABASE_MODE)
        return self

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def __enter__(self) -> Database:
        return self.open()

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @property
    def connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise StorageError("database is not open", path=str(self.path))
        return self._connection

    # -- transactions -------------------------------------------------------

    @contextmanager
    def transaction(self) -> Iterator[Database]:
        """Run a block inside one write transaction, or a savepoint if nested."""
        connection = self.connection
        outermost = self._depth == 0
        savepoint = f"hb_sp_{self._depth}"
        try:
            connection.execute("BEGIN IMMEDIATE" if outermost else f"SAVEPOINT {savepoint}")
        except sqlite3.Error as exc:
            raise StorageError("cannot begin a transaction", path=str(self.path)) from exc
        self._depth += 1
        try:
            yield self
        except BaseException:
            self._depth -= 1
            if outermost:
                connection.execute("ROLLBACK")
            else:
                connection.execute(f"ROLLBACK TO {savepoint}")
                connection.execute(f"RELEASE {savepoint}")
            raise
        else:
            self._depth -= 1
            if outermost:
                connection.execute("COMMIT")
            else:
                connection.execute(f"RELEASE {savepoint}")

    @property
    def in_transaction(self) -> bool:
        return self._depth > 0

    # -- queries ------------------------------------------------------------

    def execute(self, sql: str, params: Sequence[object] | Mapping[str, object] = ()) -> int:
        """Run a statement and return the number of rows it touched."""
        try:
            cursor = self.connection.execute(sql, params)
        except sqlite3.IntegrityError as exc:
            raise StorageError("database refused the write", reason=str(exc)) from exc
        except sqlite3.Error as exc:
            raise StorageError("database statement failed", reason=str(exc)) from exc
        return cursor.rowcount

    def insert(self, sql: str, params: Sequence[object] | Mapping[str, object] = ()) -> int:
        """Run an insert and return ``lastrowid``."""
        self.execute(sql, params)
        return int(self.connection.execute("SELECT last_insert_rowid()").fetchone()[0])

    def query_one(
        self, sql: str, params: Sequence[object] | Mapping[str, object] = ()
    ) -> sqlite3.Row | None:
        try:
            return cast(sqlite3.Row | None, self.connection.execute(sql, params).fetchone())
        except sqlite3.Error as exc:
            raise StorageError("database query failed", reason=str(exc)) from exc

    def query_all(
        self, sql: str, params: Sequence[object] | Mapping[str, object] = ()
    ) -> list[sqlite3.Row]:
        try:
            return self.connection.execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            raise StorageError("database query failed", reason=str(exc)) from exc

    def scalar(
        self, sql: str, params: Sequence[object] | Mapping[str, object] = ()
    ) -> object | None:
        row = self.query_one(sql, params)
        if row is None:
            return None
        return cast(object | None, row[0])

    def now_text(self) -> str:
        """The current instant rendered the way every stored timestamp is written."""
        return format_instant(self.clock.now())

    def backup_to(self, target: str | Path) -> Path:
        """Copy the live database to ``target`` with SQLite's own backup API.

        Copying the file with ``cp`` while a command is writing can capture a
        torn database; the backup API takes a consistent snapshot.
        """
        destination = Path(target)
        if destination.exists():
            raise StorageError("refusing to overwrite an existing backup", path=str(destination))
        if not destination.parent.exists():
            raise StorageError("backup directory does not exist", path=str(destination.parent))
        try:
            with sqlite3.connect(str(destination)) as target_connection:
                self.connection.backup(target_connection)
        except sqlite3.Error as exc:
            raise StorageError("backup failed", path=str(destination), reason=str(exc)) from exc
        destination.chmod(DATABASE_MODE)
        return destination

    def restore_from(self, source: str | Path, *, allow_data: bool = False) -> Path:
        """Replace this database with a verified copy of ``source``.

        A backup nobody has restored is a file, not a backup, so the restore is a
        first-class command. Three things happen before a single row is replaced:
        the source must be a SQLite file whose integrity check passes, it must not
        carry a schema this build does not know, and the database being replaced
        must be empty unless the caller says it may hold data. When it may, the
        live database is copied aside first, so a restore into the wrong path is
        recoverable rather than final.
        """
        # Imported here: `migrations` imports this module, so the name is resolved
        # when a restore actually runs rather than while the package loads.
        from specima.store.migrations import load_migrations

        origin = Path(source)
        if not origin.exists():
            raise StorageError("no such backup", path=str(origin))
        if origin.resolve() == Path(self.path).resolve():
            raise StorageError("the backup and the database are the same file", path=str(origin))
        try:
            with sqlite3.connect(str(origin)) as origin_connection:
                verdict = origin_connection.execute("PRAGMA integrity_check").fetchone()
                if verdict is None or str(verdict[0]) != "ok":
                    raise StorageError("the backup failed its integrity check", path=str(origin))
                source_versions = [
                    int(row[0])
                    for row in origin_connection.execute(
                        "SELECT version FROM schema_version ORDER BY version"
                    )
                ]
                known = [migration.version for migration in load_migrations()]
                if source_versions and max(source_versions) > max(known):
                    raise StorageError(
                        "the backup was written by a newer version",
                        path=str(origin),
                        backup_version=max(source_versions),
                        supported_version=max(known),
                    )
                if not allow_data and self._holds_data():
                    raise StorageError(
                        "the database already holds data; pass --force to replace it",
                        path=str(self.path),
                    )
                safety = self._copy_aside() if allow_data and self._holds_data() else None
                origin_connection.backup(self.connection)
        except sqlite3.Error as exc:
            raise StorageError("restore failed", path=str(origin), reason=str(exc)) from exc
        verdict = self.integrity_check()
        if verdict != "ok":
            raise StorageError(
                "the restored database failed its integrity check",
                path=str(self.path),
                verdict=verdict,
            )
        return safety or origin

    def _holds_data(self) -> bool:
        """Whether this database has any client in it, which is enough to be real."""
        if not self.table_exists("clients"):
            return False
        return self.scalar("SELECT count(*) FROM clients") not in (0, None)

    def _copy_aside(self) -> Path:
        """Keep the database being replaced, beside itself, before it is overwritten."""
        safety = Path(f"{self.path}.before-restore")
        if safety.exists():
            raise StorageError(
                "refusing to overwrite the copy left by the last restore", path=str(safety)
            )
        with sqlite3.connect(str(safety)) as destination:
            self.connection.backup(destination)
        safety.chmod(DATABASE_MODE)
        return safety

    def integrity_check(self) -> str:
        """Run SQLite's integrity check and return its verdict."""
        result = self.scalar("PRAGMA integrity_check")
        return str(result)

    def table_exists(self, name: str) -> bool:
        row = self.query_one(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        )
        return row is not None
