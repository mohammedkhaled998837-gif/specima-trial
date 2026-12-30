"""A quote's state: sent, accepted, declined, expired.

The four transitions are one subject - the offer leaving the laboratory's hands and
the client answering - and they share one move: read the quote, ask the state machine
whether the action is legal, write the new status, audit the change with its reason,
read it back.

They are functions rather than methods because the store is split by aggregate and
not by mixin: `QuoteRepository` keeps its public methods and hands each one here, so
a caller still calls `repo.accept_quote(...)` and the transition lives in one file.

`store/quotes.py` owns the pricing and the ordering; this module owns the answering.
"""

from __future__ import annotations

from typing import Any, Protocol

from specima.clock import parse_date
from specima.domain.state import advance
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.quote_records import Quote
from specima.store.validation import require_text


class QuoteBook(Protocol):
    """What a transition needs from the repository that owns the quote."""

    database: Database
    audit: AuditLog

    def get_quote(self, quote_id: str) -> Quote: ...


def send_quote(book: QuoteBook, *, actor: str, quote_id: str) -> Quote:
    """Hand the offer to the client; it now stands until it expires."""
    return move(book, actor=actor, quote_id=quote_id, action="send")


def accept_quote(book: QuoteBook, *, actor: str, quote_id: str) -> Quote:
    """Record the client's acceptance of a sent quote."""
    return move(book, actor=actor, quote_id=quote_id, action="accept")


def decline_quote(
    book: QuoteBook, *, actor: str, quote_id: str, reason: str | None = None
) -> Quote:
    """Record that the client turned the offer down, with the reason when given."""
    return move(book, actor=actor, quote_id=quote_id, action="decline", reason=reason)


def expire_quotes(book: QuoteBook, *, actor: str, as_of: str) -> list[Quote]:
    """Close every sent quote whose window ended before ``as_of``."""
    today = parse_date(as_of)
    stale = book.database.query_all(
        """
        SELECT id FROM quotes
        WHERE status = 'sent' AND valid_until < ?
        ORDER BY valid_until, id
        """,
        (today.isoformat(),),
    )
    return [move(book, actor=actor, quote_id=str(row["id"]), action="expire") for row in stale]


def move(
    book: QuoteBook, *, actor: str, quote_id: str, action: str, reason: str | None = None
) -> Quote:
    """Apply one transition, refusing the ones the state machine does not allow.

    The state machine is the only authority on which moves are legal; this function
    does not second-guess it. The audit entry carries the status before, the status
    after and the reason when the caller gave one.
    """
    quote = book.get_quote(quote_id)
    new_status = advance("quote", quote.status, action)
    book.database.execute(
        "UPDATE quotes SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, book.database.now_text(), quote_id),
    )
    after: dict[str, Any] = {"status": new_status}
    if reason is not None:
        after["reason"] = require_text(reason, "reason")
    book.audit.record(
        actor=actor,
        action=f"quote.{action}",
        entity_type="quote",
        entity_id=quote_id,
        before={"status": quote.status},
        after=after,
    )
    return book.get_quote(quote_id)
