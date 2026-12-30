"""Table and column names that reach SQL text.

Values are always bound parameters; identifiers cannot be. The rule is that an
identifier comes from a closed set declared in code, never from user input, and
:func:`table_name` is the only way one gets into a statement. A name outside the
set raises a typed error rather than reaching the database.
"""

from collections.abc import Collection

from specima.errors import InputError

REPORTABLE_TABLES = frozenset(
    {"clients", "samples", "sample_tests", "results", "invoices", "payments"}
)
NUMBERED_TABLES = frozenset({"invoices", "credit_notes", "quotes"})
CODE_TABLES = frozenset({"clients", "samples", "instruments", "sites"})

# The orderings a list command may ask for, spelled out so no caller's string
# reaches the SQL.
ORDERINGS = {
    "client_code": "code",
    "sample_collected": "collected_at, code",
    "instrument_code": "code",
    "run_created": "created_at DESC, code DESC",
}


def table_name(value: str, *, allowed: Collection[str]) -> str:
    """Return ``value`` if it is one of the allowed table names."""
    if not isinstance(value, str):
        raise InputError("a table name must be text", value=repr(value))
    if value not in allowed:
        raise InputError("unknown table", table=value, allowed=sorted(allowed))
    return value


def count_sql(name: str, *, allowed: Collection[str]) -> str:
    """A ``count(*)`` statement for an allowlisted table.

    Every count in the reports and in ``db status`` needs the same guard: the
    table name reaches SQL text, so it passes the allowlist first. Keeping the
    statement in one function means there is one place to audit, not one per
    caller.
    """
    return f"SELECT count(*) FROM {table_name(name, allowed=allowed)}"  # nosec B608
