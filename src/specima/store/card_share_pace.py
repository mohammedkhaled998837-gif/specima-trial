"""Whether more of the money is arriving by card than it did a year ago.

A card receipt costs a fee and a transfer costs nothing, so the share of the money that comes in by
card is a running cost the laboratory pays on every invoice it settles. The month report says what
that share was; it does not say whether it is drifting, and a drift is the thing worth acting on
because the acquirer's rate is negotiated once a year.

Each row is a month with the money received, the part of it that came by card, the card share in
basis points and the same month a year earlier. Reversed payments are not money that arrived and are
left out, here as in the receipts reports.
"""

from typing import Any

from specima.store.base import Database
from specima.store.payment_receipts import receipts_by_month_and_method
from specima.store.reports import day_window, prior_year_window

BASIS_POINTS = 10_000
CARD = "card"


def _shares(database: Database, *, since: str, until: str) -> dict[str, tuple[int, int]]:
    totals: dict[str, tuple[int, int]] = {}
    for row in receipts_by_month_and_method(database, since=since, until=until):
        month = str(row["month"])
        received, card = totals.get(month, (0, 0))
        amount = int(row["amount_cents"])
        received += amount
        if row["method"] == CARD:
            card += amount
        totals[month] = (received, card)
    return totals


def card_share_pace(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month: money received, the card part, and the card share a year earlier."""
    start, end = day_window(since, until)
    current = _shares(database, since=start, until=end)
    earlier_since, earlier_until = prior_year_window(start, end)
    earlier = _shares(database, since=earlier_since, until=earlier_until)
    rows: list[dict[str, Any]] = []
    for month in sorted(current):
        received, card = current[month]
        prior_month = f"{int(month[:4]) - 1}{month[4:]}"
        prior_received, prior_card = earlier.get(prior_month, (0, 0))
        share = 0 if received == 0 else card * BASIS_POINTS // received
        prior_share = 0 if prior_received == 0 else prior_card * BASIS_POINTS // prior_received
        entry: dict[str, Any] = {
            "month": month,
            "prior_month": prior_month,
            "receipts": received,
            "card_cents": card,
            "share_bp": share,
            "prior_receipts": prior_received,
            "prior_share_bp": prior_share,
        }
        if prior_received > 0:
            entry["change_bp"] = share - prior_share
        rows.append(entry)
    return rows
