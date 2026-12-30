"""Schema migrations: append-only, contiguous, applied one at a time.

A migration file is named ``NNNN_name.sql`` and is never edited once released:
a released file has been applied on somebody's depot database, so changing it
would leave two databases with the same version number and different tables.
Corrections arrive as the next numbered file.

:func:`apply_migrations` refuses to run when the recorded history is not a
prefix of the files on disk. That catches the two ways a schema history breaks
in practice: a database written by a newer release (a version on disk is
missing here), and a database whose history was tampered with.
"""

import re
from importlib import resources

from specima.clock import format_instant
from specima.errors import MigrationError
from specima.records import record
from specima.store.base import Database

MIGRATION_PATTERN = re.compile(r"^(?P<version>\d{4})_(?P<name>[a-z0-9_]+)\.sql$")
SCHEMA_TABLE = "schema_version"


@record
class Migration:
    """One numbered schema change."""

    version: int
    name: str
    sql: str

    @property
    def filename(self) -> str:
        return f"{self.version:04d}_{self.name}.sql"


def load_migrations() -> tuple[Migration, ...]:
    """Read every migration shipped with this release, in order."""
    package = resources.files("specima.store.sql")
    found: list[Migration] = []
    for entry in sorted(package.iterdir(), key=lambda item: item.name):
        match = MIGRATION_PATTERN.match(entry.name)
        if not match:
            continue
        found.append(
            Migration(
                version=int(match.group("version")),
                name=match.group("name"),
                sql=entry.read_text(encoding="utf-8"),
            )
        )
    return _check_contiguous(tuple(found))


def applied_versions(database: Database) -> list[int]:
    """The versions this database has recorded, in order."""
    if not database.table_exists(SCHEMA_TABLE):
        return []
    rows = database.query_all(
        f"SELECT version FROM {SCHEMA_TABLE} ORDER BY version"  # nosec B608
    )
    return [int(row["version"]) for row in rows]


def pending_migrations(database: Database) -> list[Migration]:
    """Migrations this database has not applied yet."""
    applied = applied_versions(database)
    known = load_migrations()
    known_versions = [migration.version for migration in known]
    unknown = [version for version in applied if version not in known_versions]
    if unknown:
        raise MigrationError("database has migrations this release does not know", versions=unknown)
    return [migration for migration in known if migration.version not in applied]


def apply_migrations(database: Database) -> list[Migration]:
    """Apply every pending migration and return the ones that ran."""
    pending = pending_migrations(database)
    if not pending:
        return []
    database.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA_TABLE} (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    applied: list[Migration] = []
    for migration in pending:
        try:
            with database.transaction():
                for statement in split_statements(migration.sql):
                    database.execute(statement)
                database.execute(
                    f"INSERT INTO {SCHEMA_TABLE} (version, name, applied_at)"  # nosec B608
                    " VALUES (?, ?, ?)",
                    (migration.version, migration.name, format_instant(database.clock.now())),
                )
        except MigrationError:
            raise
        except Exception as exc:
            raise MigrationError(
                "migration did not apply",
                version=migration.version,
                name=migration.name,
                reason=str(exc),
            ) from exc
        applied.append(migration)
    return applied


def split_statements(sql: str) -> list[str]:
    """Split a migration file into statements without breaking string literals.

    ``executescript`` is not used because it commits any open transaction before
    it runs, which would leave a migration half applied with no way to roll it
    back. Statements are therefore executed one at a time inside the migration's
    own transaction.
    """
    statements: list[str] = []
    current: list[str] = []
    in_string = False
    index = 0
    while index < len(sql):
        char = sql[index]
        if in_string:
            current.append(char)
            if char == "'":
                if index + 1 < len(sql) and sql[index + 1] == "'":
                    current.append("'")
                    index += 1
                else:
                    in_string = False
            index += 1
            continue
        if char == "'":
            in_string = True
            current.append(char)
            index += 1
            continue
        if char == "-" and sql[index : index + 2] == "--":
            newline = sql.find("\n", index)
            index = len(sql) if newline == -1 else newline + 1
            continue
        if char == ";":
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
            index += 1
            continue
        current.append(char)
        index += 1
    trailing = "".join(current).strip()
    if trailing:
        statements.append(trailing)
    return statements


def _check_contiguous(migrations: tuple[Migration, ...]) -> tuple[Migration, ...]:
    if not migrations:
        raise MigrationError("no migrations were found")
    expected = list(range(1, len(migrations) + 1))
    actual = [migration.version for migration in migrations]
    if actual != expected:
        raise MigrationError(
            "migration numbering has a gap or a duplicate", expected=expected, actual=actual
        )
    return migrations
