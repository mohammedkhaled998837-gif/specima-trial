"""Credit headroom: how much room an account has left under its ceiling.

The rules worth testing are that an account with no ceiling is not listed, that a breached account
reports the overage and comes first, and that a zero ceiling is a stop rather than an absence.
"""

from __future__ import annotations

from lab_setup import START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.clients import ClientRepository
from specima.store.credit_limit import credit_headroom
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _client(database: Database, code: str, *, limit: int | None) -> str:
    created = ClientRepository(database).create(actor="nour", code=code, name=f"{code} Ltd")
    if limit is not None:
        database.execute(
            "UPDATE clients SET credit_limit_cents = ? WHERE id = ?", (limit, created.id)
        )
    return created.id


def _invoice(database: Database, client_id: str, *, suffix: str, total: int) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-10-01', '2026-10-31', 'issued', '2026-10-05', '2026-11-04',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            client_id,
            total,
            total,
            NOW,
            NOW,
        ),
    )


def test_an_account_with_no_ceiling_is_not_listed(database: Database) -> None:
    _client(database, "NOLIM-1", limit=None)
    assert credit_headroom(database, at=AT) == []


def test_a_breached_account_reports_the_overage_and_comes_first(database: Database) -> None:
    over = _client(database, "OVER-1", limit=100_000)
    within = _client(database, "WITHIN-1", limit=500_000)
    _invoice(database, over, suffix="a", total=150_000)
    _invoice(database, within, suffix="b", total=50_000)
    rows = credit_headroom(database, at=AT)
    assert [(row["client"], row["state"], row["over_cents"]) for row in rows] == [
        ("OVER-1", "over", 50_000),
        ("WITHIN-1", "within", 0),
    ]
    assert rows[1]["headroom_cents"] == 450_000


def test_a_zero_ceiling_is_a_stop(database: Database) -> None:
    stopped = _client(database, "STOP-1", limit=0)
    _invoice(database, stopped, suffix="c", total=1_000)
    rows = credit_headroom(database, at=AT, only_breached=True)
    assert [(row["client"], row["state"], row["used_bp"]) for row in rows] == [
        ("STOP-1", "over", 10_000)
    ]
