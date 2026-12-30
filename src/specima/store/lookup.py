"""Looking a row up by its code.

Clients, samples and instruments all carry a human code, and every one of them
answers the same question: the record with this code, or nothing. The SQL differs
only in the table, which is why the table comes from a closed allowlist rather
than from a caller's string.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping

from specima.errors import require_found
from specima.store.base import Database
from specima.store.sqlident import CODE_TABLES, ORDERINGS, table_name


def row_by_code(database: Database, *, table: str, code: str) -> sqlite3.Row | None:
    """The row with this code in one of the tables that carry codes."""
    safe = table_name(table, allowed=CODE_TABLES)
    return database.query_one(f"SELECT * FROM {safe} WHERE code = ?", (code,))  # nosec B608


def filtered_rows(
    database: Database,
    *,
    table: str,
    filters: Mapping[str, object],
    order_by: str,
) -> list[sqlite3.Row]:
    """Rows from one table, filtered on equality, in the order asked for.

    Five repositories answer "the rows of one table, optionally narrowed", and
    each was building the same clause list. The table and the ordering come from
    closed allowlists because they are the only parts that cannot be bound.
    """
    safe_table = table_name(table, allowed=CODE_TABLES)
    safe_order = ORDERINGS[order_by]
    clauses = [f"{column} = ?" for column in filters]
    where = "" if not clauses else " WHERE " + " AND ".join(clauses)
    return database.query_all(
        f"SELECT * FROM {safe_table}{where} ORDER BY {safe_order}",  # nosec B608
        tuple(filters.values()),
    )


def client_id_by_code(database: Database, client_code: str) -> str:
    """The client id behind an account code, or the documented not-found refusal.

    Four reports narrow to one client, and each looked the code up the same way. The
    code is read the way it is stored - trimmed and upper-cased - so an account cannot
    be missed by typing it the way a person says it.
    """
    row = require_found(
        database.query_one("SELECT id FROM clients WHERE code = ?", (client_code.strip().upper(),)),
        "no such client",
        code=client_code,
    )
    return str(row["id"])


def site_id_by_code(database: Database, site_code: str) -> str:
    """The site id behind a monitoring site code, or the documented not-found refusal.

    A site code is typed the way a person says it and stored upper-cased, and the reports that read
    one site need the id the queries bind rather than the row.
    """
    row = require_found(
        database.query_one("SELECT id FROM sites WHERE code = ?", (site_code.strip().upper(),)),
        "no such site",
        code=site_code,
    )
    return str(row["id"])


def client_filter(
    database: Database,
    clauses: list[str],
    parameters: list[object],
    client_code: str | None,
    *,
    column: str = "i.client_id",
) -> None:
    """Narrow a query to one client, in the one place that knows how.

    Four reports take a client code and each wrote the same two lines: append the clause and
    resolve the code to its id. The resolution raises when the code is unknown, which is the
    behaviour every caller wants, so it is not optional here.
    """
    if client_code is None:
        return
    clauses.append(f"{column} = ?")
    parameters.append(client_id_by_code(database, client_code))
