"""Why the money went back and why the work stopped: the reason recorded at the time.

Every state change in the laboratory is audited with the reason the operator typed, and until now
that reason was only readable one entry at a time. The question a manager asks is not what happened
to invoice 4412 but what keeps happening: which reasons come up month after month, and what each
one costs.

The reason lives in the audit entry's `after_json` under `reason`, so these reads go through the
audit table and join the row the entry is about - the invoice, the ordered test - to put a value
on it. An entry with no reason on it is kept as `unsaid` rather than dropped, because a change
nobody explained is the one worth seeing.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_after, day_window

VOID_REASONS_SQL = """
    SELECT substr(a.at, 1, 7) AS month,
           coalesce(json_extract(a.after_json, '$.reason'), '') AS reason,
           count(*) AS invoices,
           coalesce(sum(i.total_cents), 0) AS voided_cents
    FROM audit_entries a
    LEFT JOIN invoices i ON i.id = a.entity_id
    WHERE a.action = 'invoice.void' AND coalesce(i.voided_draft,0)=0
      AND a.at >= ? AND a.at < ?
    GROUP BY month, reason
    ORDER BY month, voided_cents DESC, reason
"""

CANCEL_REASONS_SQL = """
    SELECT substr(a.at, 1, 7) AS month,
           coalesce(json_extract(a.after_json, '$.reason'), '') AS reason,
           count(*) AS tests,
           coalesce(sum(t.price_cents), 0) AS cancelled_cents
    FROM audit_entries a
    LEFT JOIN sample_tests t ON t.id = a.entity_id
    WHERE a.action = 'test.cancel'
      AND a.at >= ? AND a.at < ?
    GROUP BY month, reason
    ORDER BY month, cancelled_cents DESC, reason
"""


REQUEUE_REASONS_SQL = """
    SELECT substr(a.at, 1, 7) AS month,
           coalesce(json_extract(a.after_json, '$.reason'), '') AS reason,
           count(*) AS tests,
           coalesce(sum(t.price_cents), 0) AS requeued_cents
    FROM audit_entries a
    LEFT JOIN sample_tests t ON t.id = a.entity_id
    WHERE a.action = 'test.requeue'
      AND a.at >= ? AND a.at < ?
    GROUP BY month, reason
    ORDER BY month, tests DESC, reason
"""


def _share(rows: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    """Fill in each row's share of its month in basis points, from the column named."""
    totals: dict[str, int] = {}
    for row in rows:
        month = str(row["month"])
        totals[month] = totals.get(month, 0) + int(row[field])
    for row in rows:
        total = totals[str(row["month"])]
        row["share_bp"] = 0 if total == 0 else int(row[field]) * 10_000 // total
    return rows


def _reason(raw: Any) -> str:
    """The reason as it was typed, or the word for a change nobody explained."""
    text = "" if raw is None else str(raw).strip()
    return text or "unsaid"


def void_reasons(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and reason: the invoices voided and what they came to."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(VOID_REASONS_SQL, (start, day_after(end))):
        rows.append(
            {
                "month": str(row["month"]),
                "reason": _reason(row["reason"]),
                "invoices": int(str(row["invoices"])),
                "voided_cents": int(str(row["voided_cents"])),
            }
        )
    return _share(rows, "voided_cents")


def cancel_reasons(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and reason: the ordered tests cancelled and what they would have billed."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(CANCEL_REASONS_SQL, (start, day_after(end))):
        rows.append(
            {
                "month": str(row["month"]),
                "reason": _reason(row["reason"]),
                "tests": int(str(row["tests"])),
                "cancelled_cents": int(str(row["cancelled_cents"])),
            }
        )
    return _share(rows, "cancelled_cents")


def requeue_reasons(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and reason: the tests put back on the worklist and what they were worth.

    A requeue is the run that stopped, not the client's change of mind: the test is still owed,
    it just lost its place. Reading the reasons month by month says whether the bench is losing
    work to instrument failures, to staffing, or to runs started by mistake.
    """
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(REQUEUE_REASONS_SQL, (start, day_after(end))):
        rows.append(
            {
                "month": str(row["month"]),
                "reason": _reason(row["reason"]),
                "tests": int(str(row["tests"])),
                "requeued_cents": int(str(row["requeued_cents"])),
            }
        )
    return _share(rows, "tests")


def last_reason(database: Database, *, action: str, entity_id: str) -> str | None:
    """The reason recorded on the newest entry of one action about one row, if any.

    One command shows it: `invoice show` prints why an invoice was voided. The reason was already
    on file in the audit entry, and the operator could only find it by reading the log.
    """
    row = database.query_one(
        """
        SELECT coalesce(json_extract(after_json, '$.reason'), '') AS reason
        FROM audit_entries
        WHERE action = ? AND entity_id = ?
        ORDER BY at DESC
        LIMIT 1
        """,
        (action, entity_id),
    )
    if row is None:
        return None
    reason = str(row["reason"]).strip()
    return reason or None
