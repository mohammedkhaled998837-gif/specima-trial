"""Business dates, document references and the common journal for money reports."""

from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.lookup import client_id_by_code


def money_day(database: Database, text: str, event: str) -> date:
    day = parse_date(text)
    if day > database.clock.today():
        raise InputError(f"{event} cannot be in the future", day=text)
    return day


def correction_steps(database: Database, invoice_id: str) -> str:
    bill = database.query_one(
        """SELECT i.number,i.status,i.credited_cents,i.period_start,i.period_end,c.code,
            EXISTS(SELECT 1 FROM billed_work w WHERE w.invoice_id=i.id) AS has_work
            FROM invoices i JOIN clients c ON c.id=i.client_id WHERE i.id=?""",
        (invoice_id,),
    )
    if bill is None:
        return "Check invoice list."
    number = bill["number"]
    if bill["status"] == "void":
        replacement = database.scalar(
            "SELECT number FROM invoices WHERE reissued_from_id=?", (invoice_id,)
        )
        if replacement:
            return f"Check invoice show {replacement}."
        return f"Use invoice reissue {number} --on {database.clock.today()}."
    if bill["status"] == "draft":
        return f"Use invoice lines {number}, then invoice issue {number}."
    steps = [
        f'payment unapply "{row["reference"]}" --invoice {number} --reason correction '
        f"--allocation {row['id']}"
        for row in database.query_all(
            "SELECT p.reference,a.id FROM payment_allocations a "
            "JOIN payments p ON p.id=a.payment_id"
            " WHERE a.invoice_id=? AND a.reversed_at IS NULL ORDER BY a.created_at, a.rowid",
            (invoice_id,),
        )
    ]
    if bill["credited_cents"]:
        blockers = " ".join(steps)
        return (
            f"Credit notes prevent voiding. Check invoice credits {number}. "
            f"For a line correction use invoice correct {number} --help. "
            + (f"To release applied cash only: {blockers}" if blockers else "")
        )
    steps.append(f"invoice void {number} --reason correction")
    if bill["has_work"]:
        steps.append(
            f"invoice build --client {bill['code']} "
            f"--period {bill['period_start']}..{bill['period_end']} "
            f"--issue-date {database.clock.today()}"
        )
        steps.append("invoice add-line NEW_NUMBER --description TEXT --amount PRICE")
    else:
        steps.append(f"invoice reissue {number} --on {database.clock.today()}")
    return f"For a quantity or description use invoice correct {number} --help. " + " Then ".join(
        steps
    )


def movements(
    database: Database, *, until: str, since: str = "0001-01-01", client_id: str | None = None
) -> list[Any]:
    """Signed postings. A date window includes the whole last business day."""
    return database.query_all(
        "SELECT * FROM money_movements WHERE day BETWEEN ? AND ?"
        " AND (? IS NULL OR client_id=?) ORDER BY day,document,kind",
        (since, until, client_id, client_id),
    )


# Reconstruct live rows at a cutoff for reports about documents rather than flows.
# The main schema qualification keeps the source distinct from the dated relations.
_HISTORY = """
WITH cutoff(day) AS (VALUES (?)),
 journal AS (SELECT m.* FROM main.money_movements m WHERE m.day <= (SELECT day FROM cutoff)),
 payment_allocations AS (
   SELECT id,payment_id,invoice_id,amount_cents,created_at,NULL AS reversed_at
   FROM main.payment_allocations WHERE substr(created_at,1,10)<=(SELECT day FROM cutoff)
   AND (reversed_at IS NULL OR substr(reversed_at,1,10)>(SELECT day FROM cutoff))
 ),
 payment_refunds AS (SELECT * FROM main.payment_refunds
 WHERE refunded_on<=(SELECT day FROM cutoff)),
 credit_notes AS (SELECT * FROM main.credit_postings WHERE issued_on<=(SELECT day FROM cutoff)),
 invoice_reminders AS (SELECT * FROM main.invoice_reminders
 WHERE sent_on<=(SELECT day FROM cutoff)),
 invoice_plans AS (
    SELECT id,invoice_id,agreed_on,first_on,every_days,installments,amount_cents,note,
           CASE WHEN released_on<=(SELECT day FROM cutoff) THEN released_on END AS released_on,
           released_reason,created_at
    FROM main.invoice_plans WHERE agreed_on<=(SELECT day FROM cutoff)
 ),
 quotes AS (
    SELECT q.id,q.number,q.client_id,q.issue_date,q.valid_until,q.total_cents,
           coalesce((SELECT json_extract(a.before_json,'$.status') FROM main.audit_entries a
                     WHERE a.entity_id=q.id AND a.action IN
                          ('quote.send','quote.accept','quote.decline','quote.expire')
                     AND substr(a.at,1,10)>(SELECT day FROM cutoff)
                     ORDER BY a.at,a.rowid LIMIT 1),q.status) AS status
    FROM main.quotes q WHERE q.issue_date<=(SELECT day FROM cutoff)
 ),
 clients AS (
    SELECT c.id,c.code,c.name,c.status,c.payment_terms_days,c.tax_rate_bp,
           CASE WHEN a.id IS NULL THEN c.credit_limit_cents
                ELSE json_extract(a.before_json,'$.credit_limit_cents') END AS credit_limit_cents
    FROM main.clients c LEFT JOIN main.audit_entries a ON a.rowid=(
        SELECT h.rowid FROM main.audit_entries h WHERE h.action='client.credit_limit'
        AND h.entity_id=c.id AND substr(h.at,1,10)>(SELECT day FROM cutoff)
        ORDER BY h.at,h.rowid LIMIT 1)
 ),
 payments AS (
    SELECT p.id,p.reference,p.received_on,p.method,p.amount_cents,p.created_at,
           coalesce((SELECT m.client_id FROM journal m WHERE m.payment_id=p.id
                     AND m.kind IN ('payment','transfer') GROUP BY m.client_id
                     HAVING sum(m.cash)>0),p.client_id) AS client_id,
           CASE WHEN p.reversed_on<=(SELECT day FROM cutoff)
                 OR (p.status='reversed' AND p.reversed_on IS NULL) THEN 'reversed'
                WHEN EXISTS(SELECT 1 FROM payment_allocations a WHERE a.payment_id=p.id)
                THEN 'allocated' ELSE 'received' END AS status
    FROM main.payments p WHERE p.received_on<=(SELECT day FROM cutoff)
 ),
 balances AS (
    SELECT m.invoice_id,
           -- An imported balance without any allocations is evidence of debt
           -- cleared, but never a dated receipt. The CLI flags this separately.
           CASE WHEN EXISTS (SELECT 1 FROM main.payment_allocations a
                             WHERE a.invoice_id=m.invoice_id) THEN sum(m.paid)
                ELSE i.paid_cents END AS paid,
           sum(m.credited) AS credited,sum(m.units) AS units
    FROM journal m JOIN main.invoices i ON i.id=m.invoice_id GROUP BY m.invoice_id
 ),
 invoices AS (
    SELECT i.id,i.number,i.client_id,i.issue_date,i.period_start,i.period_end,i.quote_id,
           i.created_at,i.tax_rate_bp,i.total_cents,i.net_cents,i.tax_cents,
           coalesce((SELECT json_extract(a.before_json,'$.due_date') FROM main.audit_entries a
                     WHERE a.action='invoice.redate' AND a.entity_id=i.id
                     AND substr(a.at,1,10)>(SELECT day FROM cutoff)
                     ORDER BY a.at,a.rowid LIMIT 1),i.due_date) AS due_date,
           b.paid AS paid_cents,b.credited AS credited_cents,
           CASE WHEN b.units=0 THEN 'void'
                WHEN b.paid+b.credited>=i.total_cents THEN 'paid'
                WHEN b.paid+b.credited>0 THEN 'part_paid' ELSE 'issued' END AS status
    FROM main.invoices i JOIN balances b ON b.invoice_id=i.id
    WHERE i.issue_date<=(SELECT day FROM cutoff)
 )
"""


def as_of(database: Database, day: str, sql: str, params: tuple[object, ...] = ()) -> list[Any]:
    """Read a report against the journal as it stood at the close of a day."""
    query = sql.lstrip()
    if query.upper().startswith("WITH "):
        query = ", " + query[5:]
    return database.query_all(_HISTORY + query, (parse_date(day[:10]).isoformat(), *params))


def movement_report(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """One row per posting. Applying cash changes the invoice but never the bank."""
    start = parse_date(since).isoformat()
    end = parse_date(until).isoformat()
    if start > end:
        raise InputError("the window must end on or after the day it starts")
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    clients = {r["id"]: r["code"] for r in database.query_all("SELECT id,code FROM clients")}
    numbers = {r["id"]: r["number"] for r in database.query_all("SELECT id,number FROM invoices")}
    kinds = {
        r["document"]: r["kind"]
        for r in database.query_all(
            """SELECT number AS document,
                  CASE WHEN write_off=1 THEN 'write_off' ELSE 'discount' END AS kind
           FROM credit_notes WHERE write_off=1 OR discount_bp IS NOT NULL
           UNION ALL
           SELECT i.number,substr(a.action,9)
           FROM invoices i JOIN audit_entries a ON a.entity_id=i.id
           WHERE a.action IN ('invoice.late_fee','invoice.supplement','invoice.from_quote')"""
        )
    }
    return [
        {
            "day": m["day"],
            "client": clients[m["client_id"]],
            "kind": kinds.get(m["document"], m["kind"])
            if m["kind"] in ("invoice", "credit")
            else m["kind"],
            "document": m["document"],
            "invoice": numbers.get(m["invoice_id"], ""),
            "net_cents": m["net"],
            "tax_cents": m["tax"],
            "charge_cents": m["billed"] - m["credited"],
            "applied_cents": m["paid"],
            "cash_cents": m["cash"],
        }
        for m in movements(database, since=start, until=end, client_id=client_id)
    ]
