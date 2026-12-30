"""An accepted quote past its own validity date is not ordered.

`quote order` asks whether the client accepted the offer. It did not ask whether the offer had run
out: expiry is a status a periodic pass writes, so a quote whose window closed yesterday is still
`accepted` until somebody runs `quote expire`, and work could be bought at a price that had lapsed.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.errors import RuleViolation
from specima.store.db import Database
from specima.store.quote_records import QuotedItem
from specima.store.quotes import QuoteRepository
from specima.store.samples import SampleRepository


def _sample(database: Database) -> str:
    samples = SampleRepository(database)
    sample = samples.register(
        actor="nour",
        client_id=CLIENT,
        code="NW-9101",
        matrix="groundwater",
        collected_at="2026-03-14T07:00:00Z",
    )
    samples.receive(
        actor="nour",
        sample_id=sample.id,
        received_at="2026-03-14T07:00:00Z",
        temperature_c="4.5",
        sealed=True,
        volume_ml=1000,
        hold_hours=48,
    )
    return sample.id


def _quote(database: Database, *, issue_date: str, valid_until: str) -> str:
    quotes = QuoteRepository(database)
    quote = quotes.create_quote(
        actor="nour",
        client_id=CLIENT,
        issue_date=issue_date,
        valid_until=valid_until,
        items=[QuotedItem(METHOD_ANALYTE, 1)],
    )
    quotes.send_quote(actor="nour", quote_id=quote.id)
    quotes.accept_quote(actor="nour", quote_id=quote.id)
    return quote.id


def test_a_quote_inside_its_window_is_ordered(database: Database) -> None:
    quote_id = _quote(database, issue_date="2026-03-14", valid_until="2026-04-14")
    ordered = QuoteRepository(database).order_quote(
        actor="nour", quote_id=quote_id, sample_id=_sample(database)
    )
    assert len(ordered) == 1


def test_a_quote_past_its_window_is_refused(database: Database) -> None:
    quote_id = _quote(database, issue_date="2026-03-01", valid_until="2026-03-10")
    with pytest.raises(RuleViolation) as caught:
        QuoteRepository(database).order_quote(
            actor="nour", quote_id=quote_id, sample_id=_sample(database)
        )
    assert "lapsed" in str(caught.value)
