"""The concentration report: how much of the book one client carries.

The rules worth testing are that a share is a share of the whole window, that a draft is not
revenue, and that narrowing to the top accounts does not turn a share into a share of the
shortened list.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.concentration import client_concentration
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)
SECOND = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x09" * n)


def _second_client(database: Database) -> None:
    database.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, 'SH-2', ?, ?, ?)",
        (SECOND, "Shoreline", NOW, NOW),
    )


def _invoice(
    database: Database,
    *,
    suffix: str,
    client_id: str,
    issued: str,
    cents: int,
    status: str = "issued",
) -> None:
    tax = cents // 10
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1000, ?, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            client_id,
            issued,
            issued,
            status,
            issued,
            issued,
            cents - tax,
            tax,
            cents,
            NOW,
            NOW,
        ),
    )


def test_a_share_is_a_share_of_the_whole_window(database: Database) -> None:
    _second_client(database)
    _invoice(database, suffix="a", client_id=CLIENT, issued="2026-05-04", cents=7_500)
    _invoice(database, suffix="b", client_id=SECOND, issued="2026-05-06", cents=2_500)
    rows = client_concentration(
        database, since="2026-05-01T00:00:00Z", until="2026-05-31T23:59:59Z"
    )
    assert [(row["client"], row["share_bp"], row["cumulative_bp"]) for row in rows] == [
        ("NW-1", 7_500, 7_500),
        ("SH-2", 2_500, 10_000),
    ]


def test_the_top_keeps_the_share_of_the_whole(database: Database) -> None:
    _second_client(database)
    _invoice(database, suffix="c", client_id=CLIENT, issued="2026-05-04", cents=7_500)
    _invoice(database, suffix="d", client_id=SECOND, issued="2026-05-06", cents=2_500)
    rows = client_concentration(
        database, since="2026-05-01T00:00:00Z", until="2026-05-31T23:59:59Z", top=1
    )
    assert [(row["client"], row["share_bp"]) for row in rows] == [("NW-1", 7_500)]


def test_a_draft_is_not_revenue(database: Database) -> None:
    _invoice(
        database, suffix="e", client_id=CLIENT, issued="2026-05-04", cents=1_000, status="draft"
    )
    assert (
        client_concentration(database, since="2026-05-01T00:00:00Z", until="2026-05-31T23:59:59Z")
        == []
    )


def test_a_top_below_one_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="at least one"):
        client_concentration(
            database, since="2026-05-01T00:00:00Z", until="2026-05-31T23:59:59Z", top=0
        )
