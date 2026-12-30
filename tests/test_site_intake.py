"""Site intake: how each site's samples arrived.

The rules worth testing are that a sample with no site is not counted, that the rejection share is
of the site's own samples, and that the days are the mean between collection and receipt.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.site_intake import site_intake

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _site(database: Database, code: str) -> str:
    site = new_id("sit", clock=CLOCK, random_source=lambda _: (code.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sites (id, client_id, code, name, matrix, created_at)
        VALUES (?, ?, ?, ?, 'groundwater', ?)
        """,
        (site, CLIENT, code, f"Site {code}", NOW),
    )
    return site


def _sample(
    database: Database, *, suffix: str, site: str | None, status: str, received: str
) -> None:
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, site_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'groundwater', '2026-10-01', ?, 1, ?, ?, ?)
        """,
        (
            new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"S-{suffix}",
            CLIENT,
            site,
            received,
            status,
            NOW,
            NOW,
        ),
    )


def test_the_rejection_share_is_the_sites_own(database: Database) -> None:
    site = _site(database, "SITE-1")
    _sample(database, suffix="a", site=site, status="received", received="2026-10-02T09:00:00Z")
    _sample(database, suffix="b", site=site, status="rejected", received="2026-10-04T09:00:00Z")
    rows = site_intake(database, since="2026-10-01", until="2026-10-31")
    assert [
        (row["site"], row["samples"], row["rejected"], row["rejection_bp"]) for row in rows
    ] == [("SITE-1", 2, 1, 5_000)]
    assert rows[0]["mean_days"] == 2.0


def test_a_sample_with_no_site_is_not_counted(database: Database) -> None:
    _sample(database, suffix="c", site=None, status="received", received="2026-10-02T09:00:00Z")
    assert site_intake(database, since="2026-10-01", until="2026-10-31") == []
