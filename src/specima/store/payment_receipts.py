"""What came in and what went back out: receipts by method and the refunds of a payment.

The ledger answers what a payment is worth and where it went. These three reads answer the
treasury questions beside it - how money arrived over a period, and what has already been
returned - so they are kept together and apart from the allocation rules.
"""

from typing import Any

from specima.errors import require_found
from specima.ids import validate_id
from specima.store.base import Database
from specima.store.reports import day_window


def receipts_by_method(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Money received in a window, grouped by how it arrived.

    The bank reconciliation question: the statement shows one transfer total, the card
    acquirer another, and the till a third. Grouping the payments by method gives the
    figures that should match each of them, and the count beside each total is what a
    person counts against the slips.

    A reversal offsets the receipt on its own day. The window includes both days,
    because a payment received on the last day of the month belongs to that month.
    """
    start, end = day_window(since, until)
    rows = database.query_all(
        """
        SELECT method, sum(units) AS payments,
               coalesce(sum(amount_cents), 0) AS amount_cents
        FROM receipt_postings
        WHERE received_on >= ? AND received_on <= ?
        GROUP BY method
        ORDER BY amount_cents DESC, method
        """,
        (start, end),
    )
    return [
        {
            "method": row["method"],
            "payments": int(str(row["payments"])),
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in rows
    ]


MONTH_METHOD_SQL = """
    SELECT substr(received_on, 1, 7) AS month,
           method,
           sum(units) AS payments,
           coalesce(sum(amount_cents), 0) AS amount_cents
    FROM receipt_postings
    WHERE received_on >= ? AND received_on <= ?
    GROUP BY month, method
    ORDER BY month, amount_cents DESC, method
"""


def receipts_by_month_and_method(
    database: Database, *, since: str, until: str
) -> list[dict[str, Any]]:
    """Money received per month and per method, with each method's share of its month.

    The window total says how the money arrives now; the month-by-month reading says whether
    that is changing. A laboratory moving from bank transfer to card sees it here first, and so
    does one whose card acquirer started holding settlements over a weekend.
    """
    start, end = day_window(since, until)
    staged: list[dict[str, Any]] = []
    totals: dict[str, int] = {}
    for row in database.query_all(MONTH_METHOD_SQL, (start, end)):
        month = str(row["month"])
        amount = int(str(row["amount_cents"]))
        totals[month] = totals.get(month, 0) + amount
        staged.append(
            {
                "month": month,
                "method": str(row["method"]),
                "payments": int(str(row["payments"])),
                "amount_cents": amount,
            }
        )
    for entry in staged:
        total = totals[str(entry["month"])]
        entry["share_bp"] = 0 if total == 0 else int(entry["amount_cents"]) * 10_000 // total
    return staged


def _refunded_map(database: Database, at: str | None = None) -> dict[str, int]:
    """How much of each payment has gone back out, keyed by payment id.

    Refunded money is neither allocated nor available: it left the account. The
    three reports that show what a payment still has left read this map once rather
    than each carrying the same subquery, so they cannot drift apart.
    """
    return {
        str(row["payment_id"]): int(str(row["refunded_cents"]))
        for row in database.query_all(
            "SELECT payment_id, sum(amount_cents) AS refunded_cents"
            " FROM payment_refunds WHERE refunded_on<=? GROUP BY payment_id",
            (at or "9999-12-31",),
        )
    }


def refunds_for(database: Database, *, payment_id: str) -> list[dict[str, Any]]:
    """Every refund paid out of one payment, oldest first.

    A refund is money leaving, so this is the list the client's statement and the
    bank account have to agree on: how much went back, on which day, by which route
    and why.
    """
    validate_id("pay", payment_id)
    require_found(
        database.query_one("SELECT id FROM payments WHERE id = ?", (payment_id,)),
        "no such payment",
        payment_id=payment_id,
    )
    rows = database.query_all(
        """
        SELECT id, refunded_on, method, reason, amount_cents
        FROM payment_refunds
        WHERE payment_id = ?
        ORDER BY refunded_on, id
        """,
        (payment_id,),
    )
    return [
        {
            "id": row["id"],
            "refunded_on": row["refunded_on"],
            "method": row["method"],
            "reason": row["reason"],
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in rows
    ]
