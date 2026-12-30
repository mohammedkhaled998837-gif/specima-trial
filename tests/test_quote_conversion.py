"""Quote conversion per client: the book behind the month's rate.

The rules worth testing are that a draft is in neither report, that the rate is the client's own,
and that the accepted value is counted apart from the sent value.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.quote_funnel import quote_conversion

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _quote(database: Database, *, suffix: str, status: str, total: int) -> None:
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, '2026-10-02', '2026-12-31', ?, 0, 0, ?, ?, ?)
        """,
        (
            new_id("qte", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"Q-{suffix}",
            CLIENT,
            status,
            total,
            total,
            NOW,
            NOW,
        ),
    )


def test_the_rate_is_the_clients_own(database: Database) -> None:
    _quote(database, suffix="a", status="accepted", total=100_000)
    _quote(database, suffix="b", status="declined", total=50_000)
    _quote(database, suffix="c", status="sent", total=25_000)
    rows = quote_conversion(database, since="2026-10-01", until="2026-10-31")
    assert [(row["sent"], row["accepted"], row["conversion_bp"]) for row in rows] == [(3, 1, 3_333)]
    assert (rows[0]["sent_cents"], rows[0]["accepted_cents"]) == (175_000, 100_000)


def test_a_draft_is_in_neither_report(database: Database) -> None:
    _quote(database, suffix="d", status="draft", total=80_000)
    assert quote_conversion(database, since="2026-10-01", until="2026-10-31") == []
