"""Work that is finished and nobody has billed.

A released test is work the laboratory has done and can charge for. When it sits on no invoice line
it is money that exists and has not been asked for, and nothing in the revenue reports shows it:
they read the invoices, and this work is precisely what is missing from them.

The release day decides: a test counts from the day its result was first released, which is the day
the invoice run can charge it, and its age is counted from there. The sample's hold date says when
the work had to be done and plays no part. The value is what the invoice run would charge for the
test, rush premium included.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.invoicing import RUSH_BP_SQL, line_amount
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of
from specima.store.reports import days_since

UNBILLED_SQL = f"""
    WITH finished AS (
        SELECT st.id AS test, s.code AS sample, c.code AS client, c.name AS client_name,
               m.code AS method, m.name AS method_name, st.price_cents, st.rush,
               {RUSH_BP_SQL} AS rush_bp,
               (SELECT min(substr(a.at, 1, 10)) FROM results r
                JOIN audit_entries a ON a.entity_id = r.id AND a.action = 'result.release'
                WHERE r.sample_test_id = st.id) AS released_on,
               (SELECT l.unit_price_cents FROM invoice_lines l
                JOIN main.invoices v ON v.id = l.invoice_id
                WHERE l.sample_test_id = st.id AND v.status = 'void' AND v.voided_draft = 0
                  AND coalesce(v.voided_on, '') <= (SELECT day FROM cutoff)
                ORDER BY v.voided_on DESC, v.rowid DESC LIMIT 1) AS prior_price
        FROM sample_tests st
        JOIN samples s ON s.id = st.sample_id
        JOIN clients c ON c.id = s.client_id
        JOIN method_analytes ma ON ma.id = st.method_analyte_id
        JOIN methods m ON m.id = ma.method_id
        WHERE st.status = 'released'
          AND NOT EXISTS (SELECT 1 FROM billed_work il JOIN invoices i ON i.id = il.invoice_id
                          WHERE il.sample_test_id = st.id AND i.status <> 'void')
          AND (? IS NULL OR c.id = ?)
    )
    SELECT * FROM finished WHERE released_on <= (SELECT day FROM cutoff)
    ORDER BY released_on, test
"""


def unbilled_tests(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every released test on no invoice, oldest release first, at the price a bill would carry.

    The per-client figure answers how much; the billing clerk needs which. The other unbilled
    reports add up these rows, so none of them can disagree with the list.
    """
    day = parse_date(at[:10])
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    return [
        {
            "test": str(row["test"]),
            "sample": str(row["sample"]),
            "client": str(row["client"]),
            "client_name": str(row["client_name"]),
            "method": str(row["method"]),
            "method_name": str(row["method_name"]),
            "released_on": str(row["released_on"]),
            "days": days_since(str(row["released_on"]), day),
            "price_cents": int(row["prior_price"])
            if row["prior_price"] is not None
            else line_amount(int(row["price_cents"]), bool(row["rush"]), int(row["rush_bp"])),
        }
        for row in as_of(database, at, UNBILLED_SQL, (client_id, client_id))
    ]


def unbilled_by(
    database: Database, key: str, *, at: str, client_code: str | None
) -> list[dict[str, Any]]:
    """The same tests added up per client or per method, the largest value first."""
    groups: dict[str, dict[str, Any]] = {}
    for test in unbilled_tests(database, at=at, client_code=client_code):
        # The list is oldest first, so the first test of a group carries its longest wait.
        entry = groups.setdefault(
            test[key],
            {
                key: test[key],
                "name": test[f"{key}_name"],
                "tests": 0,
                "value_cents": 0,
                "oldest_release": test["released_on"],
                "oldest_days": test["days"],
            },
        )
        entry["tests"] += 1
        entry["value_cents"] += test["price_cents"]
    return sorted(groups.values(), key=lambda row: (-row["value_cents"], row[key]))


def unbilled_work(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: released tests on no invoice, what they are worth, and the oldest release."""
    return unbilled_by(database, "client", at=at, client_code=client_code)
