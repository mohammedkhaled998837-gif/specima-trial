"""Quotes: pricing an offer, and the states an offer moves through."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from billing_setup import seed_release
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, RuleViolation, StateError
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.prices import PriceRepository
from specima.store.quote_invoicing import invoice_from_quote
from specima.store.quotes import Quote, QuotedItem, QuoteRepository

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
ANALYTE = new_id("ana", clock=CLOCK, random_source=lambda n: b"\x02" * n)
METHOD = new_id("mth", clock=CLOCK, random_source=lambda n: b"\x03" * n)
METHOD_ANALYTE = new_id("mta", clock=CLOCK, random_source=lambda n: b"\x04" * n)
OTHER_ANALYTE = new_id("ana", clock=CLOCK, random_source=lambda n: b"\x05" * n)
OTHER_METHOD_ANALYTE = new_id("mta", clock=CLOCK, random_source=lambda n: b"\x06" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    db = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(db)
    now = format_instant(START)
    db.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline', 500, 30, ?, ?)
        """,
        (CLIENT, now, now),
    )
    db.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (ANALYTE, now),
    )
    db.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'PB', 'Lead', 'mg/L', ?)
        """,
        (OTHER_ANALYTE, now),
    )
    db.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (METHOD, now),
    )
    db.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (METHOD_ANALYTE, METHOD, ANALYTE, now),
    )
    db.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.1', '0.1', 72, 4000, ?)
        """,
        (OTHER_METHOD_ANALYTE, METHOD, OTHER_ANALYTE, now),
    )
    yield db
    db.close()


def _quote(repository: QuoteRepository, *items: QuotedItem) -> Quote:
    return repository.create_quote(
        actor="nour",
        client_id=CLIENT,
        issue_date="2026-03-14",
        valid_until="2026-04-14",
        items=list(items) or [QuotedItem(METHOD_ANALYTE, 1)],
    )


def test_a_quote_prices_the_catalog_and_the_client_tax(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository, QuotedItem(METHOD_ANALYTE, 2))
    assert created.number == "QT-2026-00001"
    assert created.status == "draft"
    assert created.net_cents == 5000
    assert created.tax_cents == 250
    assert created.total_cents == 5250
    assert created.lines[0].price_source == "catalog"
    assert created.lines[0].description.startswith("IC-NO3/NO3")


def test_a_negotiated_price_answers_before_the_catalog(database: Database) -> None:
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO price_lists (id, client_id, name, effective_from, created_at)
        VALUES ('prl_1', ?, 'agreement', '2026-01-01', ?)
        """,
        (CLIENT, now),
    )
    database.execute(
        """
        INSERT INTO price_list_items (
            id, price_list_id, method_analyte_id, price_cents, rush_surcharge_bp
        ) VALUES ('pli_1', 'prl_1', ?, 1800, 0)
        """,
        (METHOD_ANALYTE,),
    )
    created = _quote(QuoteRepository(database), QuotedItem(METHOD_ANALYTE, 1))
    assert created.lines[0].unit_price_cents == 1800
    assert created.lines[0].price_source == "price_list"
    assert created.net_cents == 1800


def test_a_quote_line_amount_is_quantity_times_price(database: Database) -> None:
    created = _quote(
        QuoteRepository(database),
        QuotedItem(METHOD_ANALYTE, 3),
        QuotedItem(OTHER_METHOD_ANALYTE, 2),
    )
    assert [line.amount_cents for line in created.lines] == [7500, 8000]
    assert created.net_cents == 15500


def test_a_quote_without_lines_is_refused(database: Database) -> None:
    with pytest.raises(RuleViolation):
        QuoteRepository(database).create_quote(
            actor="nour",
            client_id=CLIENT,
            issue_date="2026-03-14",
            valid_until="2026-04-14",
            items=[],
        )


def test_a_quote_cannot_expire_before_it_is_issued(database: Database) -> None:
    with pytest.raises(InputError):
        QuoteRepository(database).create_quote(
            actor="nour",
            client_id=CLIENT,
            issue_date="2026-03-14",
            valid_until="2026-03-01",
            items=[QuotedItem(METHOD_ANALYTE, 1)],
        )


def test_an_item_that_is_not_in_the_catalog_is_refused(database: Database) -> None:
    with pytest.raises(RuleViolation):
        _quote(QuoteRepository(database), QuotedItem("mta_missing", 1))


def test_an_item_quantity_must_be_positive() -> None:
    with pytest.raises(InputError):
        QuotedItem(METHOD_ANALYTE, 0)


def test_a_quote_is_sent_and_accepted(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository)
    sent = repository.send_quote(actor="nour", quote_id=created.id)
    assert sent.status == "sent"
    accepted = repository.accept_quote(actor="nour", quote_id=created.id)
    assert accepted.status == "accepted"


def test_an_unsent_quote_cannot_be_accepted(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository)
    with pytest.raises(StateError):
        repository.accept_quote(actor="nour", quote_id=created.id)


def test_a_declined_quote_carries_its_reason(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository)
    repository.send_quote(actor="nour", quote_id=created.id)
    declined = repository.decline_quote(actor="nour", quote_id=created.id, reason="price too high")
    assert declined.status == "declined"
    entry = database.query_one(
        "SELECT after_json FROM audit_entries WHERE action = 'quote.decline'"
    )
    assert entry is not None
    assert "price too high" in str(entry["after_json"])


def test_expiring_closes_only_quotes_whose_window_ended(database: Database) -> None:
    repository = QuoteRepository(database)
    stale = _quote(repository)
    fresh = repository.create_quote(
        actor="nour",
        client_id=CLIENT,
        issue_date="2026-03-14",
        valid_until="2026-06-30",
        items=[QuotedItem(METHOD_ANALYTE, 1)],
    )
    repository.send_quote(actor="nour", quote_id=stale.id)
    repository.send_quote(actor="nour", quote_id=fresh.id)
    closed = repository.expire_quotes(actor="nour", as_of="2026-05-01")
    assert [entry.id for entry in closed] == [stale.id]
    assert repository.get_quote(stale.id).status == "expired"
    assert repository.get_quote(fresh.id).status == "sent"


def test_an_accepted_quote_is_not_expired(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository)
    repository.send_quote(actor="nour", quote_id=created.id)
    repository.accept_quote(actor="nour", quote_id=created.id)
    assert repository.expire_quotes(actor="nour", as_of="2027-01-01") == []
    assert repository.get_quote(created.id).status == "accepted"


def test_quotes_are_listed_newest_first_and_by_client(database: Database) -> None:
    repository = QuoteRepository(database)
    first = _quote(repository)
    second = repository.create_quote(
        actor="nour",
        client_id=CLIENT,
        issue_date="2026-04-01",
        valid_until="2026-05-01",
        items=[QuotedItem(METHOD_ANALYTE, 1)],
    )
    listed = repository.quotes(client_id=CLIENT)
    assert [entry.id for entry in listed] == [second.id, first.id]
    assert (
        repository.quotes(client_id=new_id("clt", clock=CLOCK, random_source=lambda n: b"\x09" * n))
        == []
    )


def test_an_open_quote_stands_until_its_last_day(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository)
    sent = repository.send_quote(actor="nour", quote_id=created.id)
    assert sent.is_open_on(datetime(2026, 4, 14, tzinfo=timezone.utc).date())
    assert not sent.is_open_on(datetime(2026, 4, 15, tzinfo=timezone.utc).date())


def _sample_for(database: Database, client_id: str, code: str) -> str:
    now = format_instant(START)
    sample_id = new_id("smp", clock=CLOCK, random_source=lambda n: code[-1].encode() * n)
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-03-14T07:00:00Z', 'received', ?, ?)
        """,
        (sample_id, code, client_id, now, now),
    )
    return sample_id


def test_an_accepted_quote_orders_its_tests_at_its_own_prices(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository, QuotedItem(METHOD_ANALYTE, 1))
    repository.send_quote(actor="nour", quote_id=created.id)
    repository.accept_quote(actor="nour", quote_id=created.id)
    sample_id = _sample_for(database, CLIENT, "NW-0009")
    ordered = repository.order_quote(actor="nour", quote_id=created.id, sample_id=sample_id)
    assert len(ordered) == 1
    row = database.query_one("SELECT price_cents, quote_id FROM sample_tests")
    assert row is not None
    assert row["price_cents"] == created.lines[0].unit_price_cents
    assert row["quote_id"] == created.id


def test_a_draft_quote_cannot_be_ordered(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository)
    sample_id = _sample_for(database, CLIENT, "NW-0009")
    with pytest.raises(RuleViolation):
        repository.order_quote(actor="nour", quote_id=created.id, sample_id=sample_id)


def test_a_quote_cannot_order_work_for_another_client(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository)
    repository.send_quote(actor="nour", quote_id=created.id)
    repository.accept_quote(actor="nour", quote_id=created.id)
    other_client = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x0a" * n)
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'AC-1', 'Another Co', 0, 30, ?, ?)
        """,
        (other_client, now, now),
    )
    sample_id = _sample_for(database, other_client, "AC-0001")
    with pytest.raises(RuleViolation):
        repository.order_quote(actor="nour", quote_id=created.id, sample_id=sample_id)


def test_a_line_covering_several_samples_is_not_ordered_on_one(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository, QuotedItem(METHOD_ANALYTE, 3))
    repository.send_quote(actor="nour", quote_id=created.id)
    repository.accept_quote(actor="nour", quote_id=created.id)
    for index in range(3):
        sample = _sample_for(database, CLIENT, f"LOT-{index}")
        placed = repository.order_quote(actor="desk", quote_id=created.id, sample_id=sample)
        assert len(placed) == 1
        assert repository.get_quote(created.id).lines[0].remaining == 2 - index
    sample_id = _sample_for(database, CLIENT, "NW-0009")
    with pytest.raises(RuleViolation, match="3 agreed, 3 ordered"):
        repository.order_quote(actor="desk", quote_id=created.id, sample_id=sample_id)


def test_a_quote_ordered_and_released_is_invoiced_at_the_quoted_price(database: Database) -> None:
    """The whole chain: offer, acceptance, work, invoice - one price throughout.

    The quote promises a price; ordering from it freezes that price on the test;
    the invoice bills what the test carries. A price list that changes in between
    must not move the bill, because the client agreed to the quote.
    """
    repository = QuoteRepository(database)
    created = _quote(repository, QuotedItem(METHOD_ANALYTE, 1))
    repository.send_quote(actor="nour", quote_id=created.id)
    repository.accept_quote(actor="nour", quote_id=created.id)
    sample_id = _sample_for(database, CLIENT, "NW-0009")
    repository.order_quote(actor="nour", quote_id=created.id, sample_id=sample_id)

    PriceRepository(database).set_price(
        actor="nour",
        client_id=CLIENT,
        list_name="later agreement",
        effective_from="2026-03-20",
        effective_to=None,
        method_analyte_id=METHOD_ANALYTE,
        price_cents=9000,
    )
    database.execute("UPDATE sample_tests SET status = 'released'")
    test_id = database.scalar("SELECT id FROM sample_tests WHERE sample_id = ?", (sample_id,))
    seed_release(database, str(test_id))
    invoice = BillingRepository(database).build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert created.lines[0].unit_price_cents == 2500
    assert invoice.net_cents == 2500
    assert invoice.total_cents == 2625


def test_expiring_twice_expires_nothing_the_second_time(database: Database) -> None:
    """Expiry is a sweep, not a queue: a second sweep over the same date finds nothing.

    The command is meant to be run by a scheduler, so it has to be safe to run twice -
    a second pass that re-expired the same quotes would write a second audit entry for
    a change that did not happen.
    """
    repository = QuoteRepository(database)
    quote = repository.send_quote(actor="nour", quote_id=_quote(repository).id)
    first = repository.expire_quotes(actor="nour", as_of="2026-04-30")
    assert [item.id for item in first] == [quote.id]
    assert repository.expire_quotes(actor="nour", as_of="2026-04-30") == []


def _accepted(database: Database) -> Quote:
    repository = QuoteRepository(database)
    created = _quote(repository, QuotedItem(METHOD_ANALYTE, 2))
    repository.send_quote(actor="nour", quote_id=created.id)
    return repository.accept_quote(actor="nour", quote_id=created.id)


def test_an_accepted_quote_is_billed_at_the_prices_it_promised(database: Database) -> None:
    """The offer is what the client agreed to, so the invoice copies the quote's money."""
    accepted = _accepted(database)
    invoice_id = invoice_from_quote(
        database, actor="nour", quote_id=accepted.id, issue_date="2026-03-20"
    )
    invoice = BillingRepository(database).get_invoice(invoice_id)
    assert invoice.total_cents == accepted.total_cents
    assert invoice.net_cents == accepted.net_cents
    assert invoice.tax_rate_bp == accepted.tax_rate_bp
    assert invoice.status == "draft"
    assert invoice.due_date == "2026-04-19", "the client's thirty days, from the issue day"
    lines = database.query_all(
        "SELECT description, quantity, unit_price_cents, amount_cents FROM invoice_lines "
        "WHERE invoice_id = ? ORDER BY position",
        (invoice_id,),
    )
    assert len(lines) == len(accepted.lines)
    assert [int(str(line["amount_cents"])) for line in lines] == [
        line.amount_cents for line in accepted.lines
    ]


def test_a_quote_is_billed_once(database: Database) -> None:
    accepted = _accepted(database)
    invoice_from_quote(database, actor="nour", quote_id=accepted.id, issue_date="2026-03-20")
    with pytest.raises(RuleViolation, match="already billed"):
        invoice_from_quote(database, actor="nour", quote_id=accepted.id, issue_date="2026-03-21")


def test_a_quote_that_was_not_accepted_is_not_billed(database: Database) -> None:
    repository = QuoteRepository(database)
    created = _quote(repository)
    with pytest.raises(RuleViolation, match="only an accepted quote"):
        invoice_from_quote(database, actor="nour", quote_id=created.id, issue_date="2026-03-20")


def test_an_invoice_cannot_be_dated_before_its_quote(database: Database) -> None:
    accepted = _accepted(database)
    with pytest.raises(InputError, match="before the quote"):
        invoice_from_quote(database, actor="nour", quote_id=accepted.id, issue_date="2026-03-01")


def test_billing_a_quote_is_audited(database: Database) -> None:
    accepted = _accepted(database)
    invoice_from_quote(database, actor="nour", quote_id=accepted.id, issue_date="2026-03-20")
    entry = database.query_one(
        "SELECT actor, after_json FROM audit_entries WHERE action = 'invoice.from_quote'"
    )
    assert entry is not None
    assert entry["actor"] == "nour"
    assert accepted.number in str(entry["after_json"])
