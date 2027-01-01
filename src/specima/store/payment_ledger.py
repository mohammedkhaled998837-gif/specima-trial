"""The payment ledger: what came in, and where it was applied.

Two read models over the payment tables. A payment can cover several invoices and
can arrive before any invoice exists, so the ledger answers both questions: where
one payment went, and what is still unapplied across a client's account. The
unapplied figure is the one the office chases.
"""

from typing import Any

from specima.clock import parse_date
from specima.errors import RuleViolation, require_found
from specima.ids import validate_id
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of
from specima.store.payment_receipts import _refunded_map, refunds_for
from specima.store.validation import require_text


def allocations_for(database: Database, *, payment_id: str) -> list[dict[str, Any]]:
    """Where one payment went: the invoices it paid, and how much of each.



    A payment can cover several invoices, so the payment row alone does not say

    which work was paid for. The allocation rows do, and their amounts add up to

    the payment's `allocated_cents` - the same figure `payment list` subtracts

    from the amount to show what is still unapplied.

    """

    validate_id("pay", payment_id)

    rows = database.query_all(
        """

        SELECT a.amount_cents AS amount_cents, a.created_at AS created_at,

               i.number AS invoice, i.status AS status

        FROM payment_allocations a

        JOIN invoices i ON i.id = a.invoice_id

        WHERE a.payment_id = ? AND a.reversed_at IS NULL

        ORDER BY a.created_at, i.number

        """,
        (payment_id,),
    )

    return [
        {
            "invoice": row["invoice"],
            "status": row["status"],
            "amount_cents": int(row["amount_cents"]),
            "allocated_at": row["created_at"],
        }
        for row in rows
    ]


def list_payments(
    database: Database,
    *,
    client_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    """Payments received, with what is still unapplied.



    Money that arrived and was not allocated is the number the office chases: it

    is a client's credit sitting in the bank account, and the allocation is what

    turns it into a paid invoice.

    """

    clauses: list[str] = []

    parameters: list[object] = []

    if client_code is not None:
        client = require_found(
            database.query_one(
                "SELECT id FROM clients WHERE code = ?", (client_code.strip().upper(),)
            ),
            "no such client",
            code=client_code,
        )

        clauses.append("p.client_id = ?")

        parameters.append(client["id"])

    if since is not None:
        clauses.append("p.received_on >= ?")
        parameters.append(parse_date(since).isoformat())
    if until is not None:
        clauses.append("p.received_on <= ?")
        parameters.append(parse_date(until).isoformat())
    where = "" if not clauses else " WHERE " + " AND ".join(clauses)

    rows = as_of(
        database,
        until or "9999-12-31",
        f"""
        SELECT p.id AS id, p.status AS status, p.amount_cents AS amount_cents,
               p.method AS method,
               p.received_on AS received_on, p.reference AS reference,
               c.code AS client,
               coalesce((SELECT sum(a.amount_cents) FROM payment_allocations a
                         WHERE a.payment_id = p.id AND a.reversed_at IS NULL), 0) AS allocated_cents
        FROM payments p
        JOIN clients c ON c.id = p.client_id{where}
        ORDER BY p.received_on DESC, p.id DESC
        """,
        tuple(parameters),
    )

    refunded = _refunded_map(database, until)

    return [
        {
            "id": row["id"],
            "client": row["client"],
            "method": row["method"],
            "received_on": row["received_on"],
            "reference": row["reference"],
            "status": row["status"],
            "amount_cents": int(row["amount_cents"]),
            "allocated_cents": int(row["allocated_cents"]),
            "refunded_cents": refunded.get(str(row["id"]), 0),
            # A reversed payment is not a client credit: the money is gone, so
            # there is nothing left to apply, whatever the arithmetic says.
            # Money refunded left the same way, which is why it comes off too.
            "unapplied_cents": 0
            if row["status"] == "reversed"
            else int(row["amount_cents"])
            - int(row["allocated_cents"])
            - refunded.get(str(row["id"]), 0),
        }
        for row in rows
    ]


def payments_for_invoice(database: Database, *, invoice_id: str) -> list[dict[str, Any]]:
    """The payments applied to one invoice, oldest first.

    The other direction of the same table: `allocations_for` answers where one payment
    went, this answers what settled one invoice. A reconciliation needs both, and the
    amounts here add up to the invoice's `paid_cents` - the figure the balance rule
    subtracts from the total.
    """
    validate_id("inv", invoice_id)
    rows = database.query_all(
        """
        SELECT p.reference AS reference, p.received_on AS received_on, p.method AS method,
               p.status AS status, a.amount_cents AS amount_cents, a.created_at AS allocated_at
        FROM payment_allocations a
        JOIN payments p ON p.id = a.payment_id
        WHERE a.invoice_id = ? AND a.reversed_at IS NULL
        ORDER BY p.received_on, a.created_at
        """,
        (invoice_id,),
    )
    return [
        {
            "reference": row["reference"],
            "received_on": row["received_on"],
            "method": row["method"],
            "status": row["status"],
            "amount_cents": int(str(row["amount_cents"])),
            "allocated_at": row["allocated_at"],
        }
        for row in rows
    ]


def receipt_for(database: Database, *, payment_id: str) -> dict[str, Any]:
    """One payment as a receipt: who paid, how, and what it settled.

    A client asks for a receipt the moment the money leaves, and the payment row alone
    does not answer what it paid for. This carries the payment's own facts, the client it
    came from, the invoices it was applied to, and the part of it that no invoice has
    claimed yet - which is the figure the office still has to place.
    """
    validate_id("pay", payment_id)
    row = require_found(
        database.query_one(
            """
            SELECT p.id AS id, p.reference AS reference, p.amount_cents AS amount_cents,
                   p.method AS method, p.received_on AS received_on, p.status AS status,
                   p.external_reference AS external_reference,
                   c.code AS client, c.name AS client_name
            FROM payments p
            JOIN clients c ON c.id = p.client_id
            WHERE p.id = ?
            """,
            (payment_id,),
        ),
        "no such payment",
        payment_id=payment_id,
    )
    applied = allocations_for(database, payment_id=payment_id)
    allocated = sum(int(item["amount_cents"]) for item in applied)
    returned = sum(
        int(item["amount_cents"]) for item in refunds_for(database, payment_id=payment_id)
    )
    amount = int(str(row["amount_cents"]))
    return {
        "id": row["id"],
        "reference": row["reference"],
        "client": row["client"],
        "client_name": row["client_name"],
        "received_on": row["received_on"],
        "method": row["method"],
        "status": row["status"],
        "external_reference": row["external_reference"],
        "amount_cents": amount,
        "allocated_cents": allocated,
        "refunded_cents": returned,
        "unapplied_cents": 0 if row["status"] == "reversed" else amount - allocated - returned,
        "applied_to": applied,
    }


def unapplied_payments(
    database: Database, *, client_code: str | None = None, min_days: int = 0, at: str | None = None
) -> list[dict[str, Any]]:
    """Money that arrived and no invoice has claimed, oldest first.

    This is the figure the office works from at month end: cash in the bank that the ledger
    still owes a client against. It is a client's credit, not revenue, and it is the one
    number that makes a statement and a set of invoice balances disagree - which is why it
    is listed rather than summarised away.

    ``client_code`` narrows it to one account. A payment that is fully applied has nothing
    left and is not listed, however recently it arrived.
    """
    clauses = ["p.status != 'reversed'"]
    parameters: list[object] = []
    if client_code is not None:
        clauses.append("p.client_id = ?")
        parameters.append(client_id_by_code(database, client_code))
    rows = as_of(
        database,
        at or "9999-12-31",
        f"""
        SELECT p.id AS id, p.reference AS reference, c.code AS client, p.received_on AS received_on,
               p.method AS method, p.amount_cents AS amount_cents,
               coalesce((SELECT sum(a.amount_cents) FROM payment_allocations a
                         WHERE a.payment_id = p.id
                           AND a.reversed_at IS NULL), 0) AS allocated_cents
        FROM payments p
        JOIN clients c ON c.id = p.client_id
        WHERE {" AND ".join(clauses)}
        ORDER BY p.received_on, p.id
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    refunded = _refunded_map(database, at)
    today = parse_date(at) if at else database.clock.today()
    listed: list[dict[str, Any]] = []
    for row in rows:
        amount = int(str(row["amount_cents"]))
        allocated = int(str(row["allocated_cents"]))
        returned = refunded.get(str(row["id"]), 0)
        if amount - allocated - returned <= 0:
            continue
        if min_days > 0 and (today - parse_date(str(row["received_on"]))).days < min_days:
            continue
        listed.append(
            {
                "id": row["id"],
                "reference": row["reference"],
                "client": row["client"],
                "received_on": row["received_on"],
                "method": row["method"],
                "amount_cents": amount,
                "allocated_cents": allocated,
                "refunded_cents": returned,
                "unapplied_cents": amount - allocated - returned,
            }
        )
    return listed


def transfer_payment(
    database: Database, *, actor: str, payment_id: str, to_client_code: str, reason: str
) -> dict[str, Any]:
    """Move a payment to the client it actually belongs to.

    Money arrives under the wrong account often enough that correcting it by hand is how
    a ledger drifts from the bank: the payment is deleted and re-recorded, the receipt
    number changes, and the allocation history goes with it. So the row keeps its identity
    and its reference and only the client changes.

    Only money nothing has claimed can move. A payment with a live allocation is somebody's
    settlement, and moving it would take an invoice's money away without saying so - the
    allocation has to be unapplied first, which is a decision with its own record. Money
    that has been partly refunded is refused for the same reason: the refund was a fact
    against the client who had the credit.
    """
    payment = require_found(
        database.query_one(
            """
            SELECT p.id AS id, p.reference AS reference, p.client_id AS client_id,
                   c.code AS client, p.received_on AS received_on,
                   p.amount_cents AS amount_cents, p.status AS status
            FROM payments p
            JOIN clients c ON c.id = p.client_id
            WHERE p.id = ?
            """,
            (payment_id,),
        ),
        "no such payment",
        payment_id=payment_id,
    )
    if str(payment["status"]) == "reversed":
        raise RuleViolation(
            "a reversed payment cannot be transferred",
            payment=payment["reference"],
        )
    applied = database.scalar(
        """
        SELECT coalesce(sum(amount_cents), 0) FROM payment_allocations
        WHERE payment_id = ? AND reversed_at IS NULL
        """,
        (payment_id,),
    )
    if int(str(applied or 0)) > 0:
        raise RuleViolation(
            "money that has been applied cannot change hands",
            payment=payment["reference"],
            applied_cents=int(str(applied or 0)),
        )
    refunded = _refunded_map(database).get(payment_id, 0)
    if refunded > 0:
        raise RuleViolation(
            "money that has been partly refunded cannot change hands",
            payment=payment["reference"],
            refunded_cents=refunded,
        )
    target = client_id_by_code(database, to_client_code)
    if target == str(payment["client_id"]):
        raise RuleViolation(
            "the payment already belongs to that client",
            payment=payment["reference"],
            client=to_client_code,
        )
    target_code = database.scalar("SELECT code FROM clients WHERE id = ?", (target,))
    database.execute(
        "UPDATE payments SET client_id = ? WHERE id = ?",
        (target, payment_id),
    )
    AuditLog(database).record(
        actor=actor,
        action="payment.transfer",
        entity_type="payment",
        entity_id=payment_id,
        before={"client": payment["client"]},
        after={
            "client": target_code,
            "reason": require_text(reason, "transfer reason"),
            "amount_cents": int(str(payment["amount_cents"])),
        },
    )
    return {
        "reference": payment["reference"],
        "from_client": payment["client"],
        "to_client": target_code,
        "received_on": payment["received_on"],
        "amount_cents": int(str(payment["amount_cents"])),
        "reason": reason,
    }
