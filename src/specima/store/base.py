"""The base every repository shares.

A repository is a database handle plus the audit log that records what it
changes. Both are the same for all of them, so the constructor lives here: a new
repository cannot forget to build its audit log, and the attribute names stay the
same across the store.
"""

from specima.store.audit import AuditLog
from specima.store.db import Database
from specima.store.validation import (
    clean_optional,
    require_identifier,
    require_int_in_range,
    require_text,
)

__all__ = [
    "AuditLog",
    "Database",
    "Repository",
    "clean_optional",
    "require_identifier",
    "require_int_in_range",
    "require_text",
]


class Repository:
    """A store object bound to one database and its audit log."""

    database: Database
    audit: AuditLog

    def __init__(self, database: Database) -> None:
        self.database = database
        self.audit = AuditLog(database)
