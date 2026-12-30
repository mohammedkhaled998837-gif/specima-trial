"""Negotiated prices: they must reach the ordered test and the invoice.

The defect these tests exist for: ordering a test stored the catalog price, so a
client with an agreed price list was invoiced at list price. Nothing failed,
because no test carried a price list through to an invoice.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from billing_setup import seed_release
from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.prices import PriceRepository, entries_for_client, price_for
from specima.store.quotes import QuotedItem, QuoteRepository
from specima.store.testing import TestRepository

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
COLLECTED = "2026-03-14T07:00:00Z"


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    _seed(handle)
    yield handle
    handle.close()


def _bytes(byte: bytes) -> Callable[[int], bytes]:
    """A deterministic byte source for one identifier, typed for mypy."""
    return lambda count: byte * count


def _seed(database: Database) -> None:
    now = format_instant(START)
    ids = {
        name: new_id(prefix, clock=CLOCK, random_source=_bytes(byte))
        for name, prefix, byte in (
            ("client", "clt", b"\x01"),
            ("analyte", "ana", b"\x02"),
            ("method", "mth", b"\x03"),
            ("method_analyte", "mta", b"\x04"),
            ("sample", "smp", b"\x05"),
        )
    }
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline', 500, 30, ?, ?)
        """,
        (ids["client"], now, now),
    )
    database.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (ids["analyte"], now),
    )
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (ids["method"], now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (ids["method_analyte"], ids["method"], ids["analyte"], now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', ?, 'received', ?, ?)
        """,
        (ids["sample"], ids["client"], COLLECTED, now, now),
    )


def _ids(database: Database) -> tuple[str, str, str]:
    """The three identifiers the seeded rows carry, in client, method-analyte, sample order."""
    found: list[str] = []
    for table in ("clients", "method_analytes", "samples"):
        row = database.query_one(f"SELECT id FROM {table}")
        assert row is not None, table
        found.append(str(row["id"]))
    return found[0], found[1], found[2]


def _agree_a_price(database: Database, price_cents: int) -> None:
    client_id, method_analyte_id, _ = _ids(database)
    PriceRepository(database).set_price(
        actor="nour",
        client_id=client_id,
        list_name="2026 rates",
        effective_from="2026-01-01",
        effective_to=None,
        method_analyte_id=method_analyte_id,
        price_cents=price_cents,
    )


def test_ordering_stores_the_negotiated_price(database: Database) -> None:
    _agree_a_price(database, 1800)
    _, method_analyte_id, sample_id = _ids(database)
    ordered = TestRepository(database).order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=method_analyte_id
    )
    assert ordered.price_cents == 1800


def test_without_an_agreement_the_catalog_price_is_used(database: Database) -> None:
    _, method_analyte_id, sample_id = _ids(database)
    ordered = TestRepository(database).order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=method_analyte_id
    )
    assert ordered.price_cents == 2500


def test_an_agreement_outside_its_window_does_not_apply(database: Database) -> None:
    client_id, method_analyte_id, sample_id = _ids(database)
    PriceRepository(database).set_price(
        actor="nour",
        client_id=client_id,
        list_name="old rates",
        effective_from="2025-01-01",
        effective_to="2025-12-31",
        method_analyte_id=method_analyte_id,
        price_cents=1500,
    )
    ordered = TestRepository(database).order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=method_analyte_id
    )
    assert ordered.price_cents == 2500


def test_the_invoice_bills_the_negotiated_price(database: Database) -> None:
    _agree_a_price(database, 1800)
    _, method_analyte_id, sample_id = _ids(database)
    ordered = TestRepository(database).order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=method_analyte_id
    )
    database.execute("UPDATE sample_tests SET status = 'released' WHERE id = ?", (ordered.id,))
    seed_release(database, ordered.id)
    client_id, _, _ = _ids(database)
    invoice = BillingRepository(database).build_invoice(
        actor="nour",
        client_id=client_id,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert invoice.net_cents == 1800
    assert invoice.tax_cents == 90
    assert invoice.total_cents == 1890


def test_setting_the_same_price_twice_updates_it(database: Database) -> None:
    _agree_a_price(database, 1800)
    _agree_a_price(database, 1700)
    client_id, _, _ = _ids(database)
    listed = PriceRepository(database).prices(client_id=client_id)
    assert len(listed) == 1
    assert listed[0].price_cents == 1700
    assert listed[0].method_code == "IC-NO3"
    assert listed[0].analyte_code == "NO3"


def test_a_window_that_ends_before_it_starts_is_refused(database: Database) -> None:
    client_id, method_analyte_id, _ = _ids(database)
    with pytest.raises(RuleViolation):
        PriceRepository(database).set_price(
            actor="nour",
            client_id=client_id,
            list_name="2026 rates",
            effective_from="2026-06-01",
            effective_to="2026-01-01",
            method_analyte_id=method_analyte_id,
            price_cents=1800,
        )


def test_the_pricing_rule_reads_the_entries_for_the_client(database: Database) -> None:
    _agree_a_price(database, 1800)
    client_id, method_analyte_id, _ = _ids(database)
    entries = entries_for_client(database, client_id)
    assert [(entry.method_analyte_id, entry.price_cents) for entry in entries] == [
        (method_analyte_id, 1800)
    ]
    resolved = price_for(
        database,
        client_id=client_id,
        method_analyte_id=method_analyte_id,
        on_date=datetime(2026, 3, 14, tzinfo=timezone.utc).date(),
    )
    assert resolved.price_cents == 1800
    assert resolved.source == "price_list"


def test_an_account_on_hold_takes_no_new_work(database: Database) -> None:
    client_id, method_analyte_id, sample_id = _ids(database)
    ClientRepository(database).set_status(actor="nour", client_id=client_id, status="on_hold")
    with pytest.raises(RuleViolation, match="on hold"):
        TestRepository(database).order_test(
            actor="nour", sample_id=sample_id, method_analyte_id=method_analyte_id
        )


def test_a_closed_account_takes_no_new_document(database: Database) -> None:
    client_id, method_analyte_id, _ = _ids(database)
    ClientRepository(database).set_status(actor="nour", client_id=client_id, status="closed")
    with pytest.raises(RuleViolation, match="closed"):
        QuoteRepository(database).create_quote(
            actor="nour",
            client_id=client_id,
            issue_date="2026-03-14",
            valid_until="2026-04-14",
            items=[QuotedItem(method_analyte_id, 1)],
        )


def test_an_account_on_hold_is_still_invoiced_for_work_under_way(database: Database) -> None:
    client_id, method_analyte_id, sample_id = _ids(database)
    ordered = TestRepository(database).order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=method_analyte_id
    )
    database.execute("UPDATE sample_tests SET status = 'released' WHERE id = ?", (ordered.id,))
    seed_release(database, ordered.id)
    ClientRepository(database).set_status(actor="nour", client_id=client_id, status="on_hold")
    invoice = BillingRepository(database).build_invoice(
        actor="nour",
        client_id=client_id,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert invoice.total_cents == 2625


def test_the_agreement_it_stores_names_the_test_it_priced(database: Database) -> None:
    """The record a price command returns has to name what it priced.

    `set_price` filled `method_code` and `analyte_code` with empty strings, so a
    caller that read the record back - the command's own output among them - was
    told the price was for nothing in particular. The codes are in the row it just
    wrote; returning them is the difference between a confirmation and a placeholder.
    """
    client_id, method_analyte_id, _ = _ids(database)
    row = database.query_one(
        """
        SELECT m.code AS method_code, a.code AS analyte_code
        FROM method_analytes ma
        JOIN methods m ON m.id = ma.method_id
        JOIN analytes a ON a.id = ma.analyte_id
        WHERE ma.id = ?
        """,
        (method_analyte_id,),
    )
    assert row is not None
    stored = PriceRepository(database).set_price(
        actor="nour",
        client_id=client_id,
        list_name="2026 rates",
        effective_from="2026-01-01",
        effective_to=None,
        method_analyte_id=method_analyte_id,
        price_cents=1800,
    )
    assert stored.method_code == row["method_code"]
    assert stored.analyte_code == row["analyte_code"]
    assert stored.method_code != ""
    assert stored.analyte_code != ""
