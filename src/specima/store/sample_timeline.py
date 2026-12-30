"""Everything that happened to one sample, in the order it happened.

The sample record says what the sample is now and the custody trail says who held it; neither says
what the whole life of the sample looked like. When a client rings about a number, the question is
always the same - when was it received, when was it run, who checked it, when was it billed - and
the answer is spread across five tables that each hold their own half of it.

This reads those tables into one list, oldest first, so the answer is one screen. Each row is one
thing that happened: the instant, the kind of event, what happened, who did it and the detail that
makes the row worth reading.
"""

from typing import Any

from specima.errors import require_found
from specima.store.base import Database

SAMPLE_SQL = """
    SELECT id, code, matrix, status, collected_at, received_at, created_at
    FROM samples
    WHERE code = ?
"""

CUSTODY_SQL = """
    SELECT at, actor, action, counterparty, note
    FROM custody_events
    WHERE sample_id = ?
"""

ORDER_SQL = """
    SELECT t.ordered_at AS at, m.code AS method, a.code AS analyte, t.price_cents, t.rush
    FROM sample_tests t
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN analytes a ON a.id = ma.analyte_id
    WHERE t.sample_id = ?
"""

RESULT_SQL = """
    SELECT r.entered_at, r.entered_by, r.verified_at, r.verified_by, r.value, r.qualifier,
           r.status, m.code AS method, a.code AS analyte
    FROM results r
    JOIN sample_tests t ON t.id = r.sample_test_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN analytes a ON a.id = ma.analyte_id
    WHERE t.sample_id = ?
"""

HOLD_SQL = """
    SELECT h.requested_at AS at, h.requested_by, h.requested_hours, h.reason, h.status
    FROM hold_extensions h
    JOIN sample_tests t ON t.id = h.sample_test_id
    WHERE t.sample_id = ?
"""

INVOICE_SQL = """
    SELECT i.issue_date AS at, i.number, l.description, l.amount_cents
    FROM invoice_lines l
    JOIN invoices i ON i.id = l.invoice_id
    JOIN sample_tests t ON t.id = l.sample_test_id
    WHERE t.sample_id = ? AND i.status <> 'void'
"""

# The order the kinds are read in when two events share an instant: a sample is registered before it
# is received, and a result is entered before it is checked. Anything else keeps its table order.
KIND_ORDER = {
    "registered": 0,
    "collected": 1,
    "received": 2,
    "custody": 3,
    "ordered": 4,
    "hold": 5,
    "entered": 6,
    "verified": 7,
    "invoiced": 8,
}


def _event(at: str, kind: str, what: str, actor: str, detail: str) -> dict[str, Any]:
    return {"at": at, "kind": kind, "what": what, "actor": actor, "detail": detail}


def sample_timeline(database: Database, *, code: str) -> list[dict[str, Any]]:
    """Every event in one sample's life, oldest first."""
    sample = require_found(
        database.query_one(SAMPLE_SQL, (code.strip().upper(),)),
        "no such sample",
        code=code,
    )
    sample_id = str(sample["id"])
    events: list[dict[str, Any]] = [
        _event(
            str(sample["collected_at"]),
            "collected",
            "collected by the client",
            "",
            str(sample["matrix"]),
        ),
        _event(
            str(sample["created_at"]),
            "registered",
            "registered in the laboratory",
            "",
            str(sample["code"]),
        ),
    ]
    if sample["received_at"] is not None:
        events.append(
            _event(str(sample["received_at"]), "received", "received at the counter", "", "")
        )
    for row in database.query_all(CUSTODY_SQL, (sample_id,)):
        events.append(
            _event(
                str(row["at"]),
                "custody",
                f"custody {row['action']}",
                str(row["actor"]),
                " ".join(
                    part
                    for part in (str(row["counterparty"] or ""), str(row["note"] or ""))
                    if part
                ),
            )
        )
    for row in database.query_all(ORDER_SQL, (sample_id,)):
        rush = " rush" if int(str(row["rush"])) else ""
        events.append(
            _event(
                str(row["at"]),
                "ordered",
                f"{row['method']} {row['analyte']}{rush}",
                "",
                f"{row['price_cents']} cents",
            )
        )
    for row in database.query_all(HOLD_SQL, (sample_id,)):
        events.append(
            _event(
                str(row["at"]),
                "hold",
                f"hold of {row['requested_hours']}h {row['status']}",
                str(row["requested_by"]),
                str(row["reason"]),
            )
        )
    for row in database.query_all(RESULT_SQL, (sample_id,)):
        value = str(row["value"]) if row["value"] is not None else str(row["qualifier"])
        events.append(
            _event(
                str(row["entered_at"]),
                "entered",
                f"{row['method']} {row['analyte']}",
                str(row["entered_by"]),
                value,
            )
        )
        if row["verified_at"] is not None:
            events.append(
                _event(
                    str(row["verified_at"]),
                    "verified",
                    f"{row['method']} {row['analyte']}",
                    str(row["verified_by"] or ""),
                    str(row["status"]),
                )
            )
    for row in database.query_all(INVOICE_SQL, (sample_id,)):
        events.append(
            _event(
                str(row["at"]),
                "invoiced",
                str(row["number"]),
                "",
                f"{row['description']} {row['amount_cents']} cents",
            )
        )
    events.sort(key=lambda item: (str(item["at"]), KIND_ORDER.get(str(item["kind"]), 9)))
    return events
