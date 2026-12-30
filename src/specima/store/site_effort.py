"""Which monitoring sites carry more of the bench than they bill for.

A client with six sites is six accounts inside one, and the work is not spread evenly: the site on a
quarterly permit sends one sample, the one on a discharge consent sends twelve a year with a full
suite on each. The site reports say what each site's samples arrived as and what it was billed, and
neither compares the two, so the site that eats the bench and pays for nothing stays invisible.

This sets each site's share of the samples received against its share of the billing, both in basis
points of the window's total. Below zero is the site carrying more intake than money, which is the
one to reprice or drop from the visit round; above zero is the site paying for capacity it does not
use.
"""

from typing import Any

from specima.store.base import Database
from specima.store.site_intake import site_intake
from specima.store.site_revenue import site_revenue

BASIS_POINTS = 10_000


def site_effort(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per site in the window: the samples, their share, the billing, its share and the gap."""
    samples: dict[tuple[str, str], int] = {}
    names: dict[tuple[str, str], str] = {}
    for row in site_intake(database, since=since, until=until):
        key = (str(row["client"]), str(row["site"]))
        names[key] = str(row["name"])
        samples[key] = samples.get(key, 0) + int(row["samples"])
    billed: dict[tuple[str, str], int] = {}
    for row in site_revenue(database, since=since, until=until, client_code=client_code):
        key = (str(row["client"]), str(row["site"]))
        names.setdefault(key, str(row["site_name"]))
        billed[key] = billed.get(key, 0) + int(row["billed_cents"])
    all_samples = sum(samples.values())
    all_billed = sum(billed.values())
    rows: list[dict[str, Any]] = []
    for key in sorted(set(samples) | set(billed)):
        client, site = key
        site_samples = samples.get(key, 0)
        site_billed = billed.get(key, 0)
        samples_share = 0 if all_samples == 0 else site_samples * BASIS_POINTS // all_samples
        money_share = 0 if all_billed == 0 else site_billed * BASIS_POINTS // all_billed
        rows.append(
            {
                "client": client,
                "site": site,
                "name": names.get(key, ""),
                "samples": site_samples,
                "samples_share_bp": samples_share,
                "billed_cents": site_billed,
                "revenue_share_bp": money_share,
                "gap_bp": money_share - samples_share,
            }
        )
    rows.sort(key=lambda item: (int(item["gap_bp"]), str(item["client"]), str(item["site"])))
    if client_code is not None:
        rows = [row for row in rows if row["client"] == client_code]
    return rows
