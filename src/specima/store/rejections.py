"""Intake quality: how much of what arrives is turned away, and why.

A rejected sample is money the laboratory will not earn and a client who has to collect again,
and the reasons are not evenly spread: one courier, one site or one preservative accounts for
most of them. This module counts what arrived in each month against what was turned away, and
names the reason that accounts for most of that month's rejections, so the argument with the
client starts from a figure.

The month is the month the sample was received, not the month it was collected: what is being
measured is the intake, and a sample that never arrived was never judged.
"""

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window

INTAKE_SQL = """
    SELECT substr(s.received_at, 1, 7) AS month, count(*) AS received,
           sum(CASE WHEN s.status = 'rejected' THEN 1 ELSE 0 END) AS rejected
    FROM samples s
    WHERE s.received_at IS NOT NULL
      AND s.received_at >= ? AND s.received_at <= ?
      AND (? IS NULL OR s.client_id = ?)
    GROUP BY month
    ORDER BY month
"""

REASON_SQL = """
    SELECT substr(s.received_at, 1, 7) AS month,
           coalesce(s.rejection_reason, 'not recorded') AS reason, count(*) AS rejected
    FROM samples s
    WHERE s.status = 'rejected'
      AND s.received_at IS NOT NULL
      AND s.received_at >= ? AND s.received_at <= ?
      AND (? IS NULL OR s.client_id = ?)
    GROUP BY month, reason
    ORDER BY month, rejected DESC, reason
"""


def intake_quality(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """What arrived each month, what was rejected, and the reason that accounts for most."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    reasons: dict[str, tuple[str, int]] = {}
    for row in database.query_all(REASON_SQL, (start, end, client_id, client_id)):
        reasons.setdefault(str(row["month"]), (str(row["reason"]), int(str(row["rejected"]))))
    months: list[dict[str, Any]] = []
    for row in database.query_all(INTAKE_SQL, (start, end, client_id, client_id)):
        received = int(str(row["received"]))
        rejected = int(str(row["rejected"]))
        reason, count = reasons.get(str(row["month"]), ("", 0))
        months.append(
            {
                "month": str(row["month"]),
                "received": received,
                "rejected": rejected,
                "rejection_bp": 0 if received == 0 else rejected * 10_000 // received,
                "top_reason": reason,
                "top_reason_count": count,
            }
        )
    return months


def rejection_reasons(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every reason a sample was turned away, month by month, with its share of the month.

    The intake report names the reason that accounts for most of a month and stops there, which
    hides the second and third reason. This lists them all: a month where one courier explains two
    thirds of the rejections and the rest are scattered is a different problem from a month where
    every rejection is the same preservative.
    """
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    totals: dict[str, int] = {}
    for row in database.query_all(REASON_SQL, (start, end, client_id, client_id)):
        month = str(row["month"])
        rejected = int(str(row["rejected"]))
        totals[month] = totals.get(month, 0) + rejected
        rows.append({"month": month, "reason": str(row["reason"]), "rejected": rejected})
    for entry in rows:
        total = totals[str(entry["month"])]
        entry["share_bp"] = 0 if total == 0 else int(entry["rejected"]) * 10_000 // total
    return rows
