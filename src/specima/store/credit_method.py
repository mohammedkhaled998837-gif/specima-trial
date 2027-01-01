"""Which methods the money came back from.

`report credit-reasons` groups the credit notes by the words on them, which is what the desk writes
down, and `report rework-methods` counts the tests that went back on the worklist. Neither says
which method's work was credited, and that is the number a quality review acts on: a method that
keeps coming back is a method whose result was wrong, not a client who changed their mind.

Each row is a method over the credit notes issued in the window whose line names one of its tests,
with the credits, what they came to, and the method's share of the window's credits in basis points.
A credit that names no line - one written off the whole invoice - cannot be attributed to a method
and is stated in its own row rather than spread across the others. The method that took the most
back comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

CREDIT_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           count(n.id) AS credits,
           coalesce(sum(n.amount_cents), 0) AS credited_cents
    FROM credit_postings n
    LEFT JOIN invoice_lines l ON l.id = n.invoice_line_id
    LEFT JOIN sample_tests t ON t.id = l.sample_test_id
    LEFT JOIN method_analytes ma ON ma.id = t.method_analyte_id
    LEFT JOIN methods m ON m.id = ma.method_id
    WHERE substr(n.issued_on, 1, 10) BETWEEN ? AND ?
    GROUP BY m.code, m.name
    ORDER BY credited_cents DESC
"""

UNATTRIBUTED = "(no line)"


def credit_method(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: the credit notes that named its work, what they came to, and the share."""
    start, end = day_window(since, until)
    collected: list[dict[str, Any]] = []
    total = 0
    for row in database.query_all(CREDIT_SQL, (start, end)):
        credited = int(str(row["credited_cents"] or 0))
        total += credited
        method = row["method"]
        collected.append(
            {
                "method": UNATTRIBUTED if method is None else str(method),
                "name": UNATTRIBUTED if method is None else str(row["name"]),
                "credits": int(str(row["credits"] or 0)),
                "credited_cents": credited,
            }
        )
    rows: list[dict[str, Any]] = []
    for item in collected:
        credited = int(item["credited_cents"])
        rows.append({**item, "share_bp": 10_000 * credited // total if total else 0})
    return sorted(rows, key=lambda item: (-int(item["credited_cents"]), str(item["method"])))
