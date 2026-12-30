"""Writing a quote document: its header, its number and its lines.

Kept beside the repository rather than inside it for the same reason the store is
split by aggregate: the file that answers "what does a quote cost" should not also
hold the four inserts that put one in the database, and `create_quote` was doing
both in one 92-line method.

Nothing here decides anything. The prices arrive resolved, the net and the tax
arrive computed, and the only rule applied is the one the document itself carries:
the line positions run from one.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from specima.domain.pricing import ResolvedPrice
from specima.ids import new_id
from specima.store.base import Database
from specima.store.numbering import next_number


def write_quote(
    database: Database,
    *,
    client_id: str,
    tax_rate_bp: int,
    issued: date,
    valid_until: date,
    net_cents: int,
    tax_cents: int,
    lines: Sequence[tuple[str, str, int, ResolvedPrice]],
) -> tuple[str, str]:
    """Insert one draft quote with its lines; return its id and its number."""
    quote_id = new_id("qte", clock=database.clock)
    number = next_number(database, table="quotes", issued=issued)
    now = database.now_text()
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            quote_id,
            number,
            client_id,
            issued.isoformat(),
            valid_until.isoformat(),
            net_cents,
            tax_rate_bp,
            tax_cents,
            net_cents + tax_cents,
            now,
            now,
        ),
    )
    write_quote_lines(database, quote_id=quote_id, lines=lines)
    return quote_id, number


def write_quote_lines(
    database: Database, *, quote_id: str, lines: Sequence[tuple[str, str, int, ResolvedPrice]]
) -> None:
    """Insert the priced lines, numbered from one in the order they were given."""
    for position, (method_analyte_id, description, quantity, resolved) in enumerate(lines, start=1):
        database.execute(
            """
            INSERT INTO quote_lines (
                id, quote_id, position, method_analyte_id, description,
                quantity, unit_price_cents, amount_cents, price_source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("qtl", clock=database.clock),
                quote_id,
                position,
                method_analyte_id,
                description,
                quantity,
                resolved.price_cents,
                quantity * resolved.price_cents,
                resolved.source,
            ),
        )
