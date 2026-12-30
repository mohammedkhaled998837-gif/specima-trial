"""A quote is ordered once, not once per sample that happens to arrive.

`quote order` refuses a quote the client has not accepted and refuses a line promising more than one
sample. It did not refuse the same accepted quote being ordered a second time on another sample, so
the promise was consumed twice at the quoted prices while the invoice from that quote covered it
once - work at a price the client agreed to pay for one sample.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.errors import RuleViolation
from specima.store.db import Database
from specima.store.quote_records import QuotedItem
from specima.store.quotes import QuoteRepository
from specima.store.samples import SampleRepository


def _accepted_quote(database: Database) -> str:
    quotes = QuoteRepository(database)
    quote = quotes.create_quote(
        actor="nour",
        client_id=CLIENT,
        issue_date="2026-03-14",
        valid_until="2026-04-14",
        items=[QuotedItem(METHOD_ANALYTE, 1)],
    )
    quotes.send_quote(actor="nour", quote_id=quote.id)
    quotes.accept_quote(actor="nour", quote_id=quote.id)
    return quote.id


def _sample(database: Database, code: str) -> str:
    """A sample booked in at the counter, with its own code."""
    samples = SampleRepository(database)
    sample = samples.register(
        actor="nour",
        client_id=CLIENT,
        code=code,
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


def test_the_first_order_places_the_tests(database: Database) -> None:
    quote_id = _accepted_quote(database)
    ordered = QuoteRepository(database).order_quote(
        actor="nour", quote_id=quote_id, sample_id=_sample(database, "NW-9001")
    )
    assert len(ordered) == 1


def test_the_second_order_on_another_sample_is_refused(database: Database) -> None:
    quote_id = _accepted_quote(database)
    quotes = QuoteRepository(database)
    quotes.order_quote(actor="nour", quote_id=quote_id, sample_id=_sample(database, "NW-9001"))
    with pytest.raises(RuleViolation) as caught:
        quotes.order_quote(actor="nour", quote_id=quote_id, sample_id=_sample(database, "NW-9002"))
    assert "already been ordered" in str(caught.value)
