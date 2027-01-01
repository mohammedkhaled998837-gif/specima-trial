"""Dated corrections to an issued line, including a settled invoice."""

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError, RuleViolation, require_found
from specima.ids import new_id
from specima.money import apply_basis_points, format_cents_plain
from specima.store.billing import BillingRepository, Invoice
from specima.store.credit_notes import _credit_split
from specima.store.money_days import correction_steps
from specima.store.numbering import next_number
from specima.store.validation import require_text


def supplement(
    repo: BillingRepository,
    *,
    actor: str,
    source: Invoice,
    description: str,
    quantity: int,
    unit: int,
    taxable: bool,
) -> Invoice:
    """Only new charges start a new term. Keep the source rate and term length."""
    database = repo.database
    if source.status in ("draft", "void") or unit <= 0 or quantity <= 0:
        raise RuleViolation(
            "A supplement needs a positive charge on an issued invoice. "
            + correction_steps(database, source.id)
        )
    description = require_text(description, "description")
    day = database.clock.today()
    due = day + (parse_date(source.due_date) - parse_date(source.issue_date))
    rate = source.tax_rate_bp if taxable else 0
    net = quantity * unit
    tax = apply_basis_points(net, rate)
    ident = new_id("inv", clock=database.clock)
    number = next_number(database, table="invoices", issued=day)
    now = database.now_text()
    database.execute(
        """INSERT INTO invoices(id,number,client_id,period_start,period_end,status,issue_date,
        due_date,net_cents,tax_rate_bp,tax_cents,total_cents,created_at,updated_at)
        VALUES(?,?,?,?,?,'draft',?,?,?,?,?,?,?,?)""",
        (
            ident,
            number,
            source.client_id,
            day.isoformat(),
            day.isoformat(),
            day.isoformat(),
            due.isoformat(),
            net,
            rate,
            tax,
            net + tax,
            now,
            now,
        ),
    )
    database.execute(
        """INSERT INTO invoice_lines(id,invoice_id,position,kind,description,quantity,
        unit_price_cents,amount_cents) VALUES(?,?,1,'surcharge',?,?,?,?)""",
        (
            new_id("inv", clock=database.clock),
            ident,
            f"{description} ({source.number})",
            quantity,
            unit,
            net,
        ),
    )
    repo.audit.record(
        actor=actor,
        action="invoice.supplement",
        entity_type="invoice",
        entity_id=ident,
        after={"source": source.number, "total_cents": net + tax},
    )
    return repo.issue_invoice(actor=actor, invoice_id=ident)


def _release(repo: BillingRepository, actor: str, bill: Invoice, excess: int, reason: str) -> None:
    """Return only the overpayment to available cash, retaining each original receipt."""
    if excess <= 0:
        return
    for row in repo.database.query_all(
        "SELECT id,payment_id,amount_cents FROM payment_allocations"
        " WHERE invoice_id=? AND reversed_at IS NULL ORDER BY created_at DESC,rowid DESC",
        (bill.id,),
    ):
        repo.unapply_allocation(
            actor=actor,
            payment_id=row["payment_id"],
            invoice_id=bill.id,
            reason=reason,
            allocation_id=row["id"],
        )
        excess -= int(row["amount_cents"])
        if excess < 0:
            repo.allocate(
                actor=actor,
                payment_id=row["payment_id"],
                invoice_id=bill.id,
                amount=format_cents_plain(-excess),
            )
        if excess <= 0:
            return
    raise RuleViolation("Paid balance has no matching allocations. Run db check-books.")


def _reduce(repo: BillingRepository, actor: str, line_id: str, net: int, reason: str) -> int:
    """Reduce the newest addition first so the unchanged balance keeps its age."""
    rows = repo.database.query_all(
        """SELECT l.id,l.invoice_id,l.position,l.amount_cents-coalesce((
           SELECT sum(n.net_cents) FROM credit_notes n WHERE n.invoice_line_id=l.id
           ),0) AS available
           FROM invoice_lines l JOIN invoices i ON i.id=l.invoice_id
           LEFT JOIN line_corrections c ON c.supplement_id=i.id
           WHERE (c.line_id=? OR l.id=?) AND i.status NOT IN ('void','draft')
           ORDER BY c.rowid DESC""",
        (line_id, line_id),
    )
    gross = 0
    for row in rows:
        take = min(net, int(row["available"]))
        if take <= 0:
            continue
        bill = repo.get_invoice(row["invoice_id"])
        _, tax = _credit_split(repo, bill, take, row["id"])
        _release(repo, actor, bill, take + tax - bill.outstanding_cents, reason)
        repo.credit_note(
            actor=actor,
            invoice_id=bill.id,
            amount=format_cents_plain(take),
            line_position=row["position"],
            issued_on=repo.database.clock.today().isoformat(),
            reason=reason,
        )
        net -= take
        gross += take + tax
        if net == 0:
            break
    if net:
        raise RuleViolation("The line has already been credited. Check invoice credits.")
    return gross


def correct(
    repo: BillingRepository,
    *,
    actor: str,
    invoice_id: str,
    position: int,
    quantity: int | None,
    description: str | None,
    reason: str,
) -> dict[str, Any]:
    """Record the revised wording and quantity without editing the sent line."""
    bill = repo.get_invoice(invoice_id)
    db = repo.database
    if bill.status in ("draft", "void"):
        raise RuleViolation(
            "Only an issued invoice can be corrected. " + correction_steps(db, invoice_id)
        )
    reason = require_text(reason, "reason")
    line = require_found(
        db.query_one(
            """SELECT l.id,l.unit_price_cents,coalesce(c.quantity,l.quantity) AS quantity,
        coalesce(c.description,l.description) AS description FROM invoice_lines l
        LEFT JOIN line_corrections c ON c.rowid=(SELECT max(rowid) FROM line_corrections
        WHERE line_id=l.id) WHERE l.invoice_id=? AND l.position=?""",
            (invoice_id, position),
        ),
        "No such line. Check invoice lines " + bill.number,
    )
    old = int(line["quantity"])
    revised = old if quantity is None else quantity
    if revised < 0:
        raise InputError("Quantity cannot be negative")
    label = line["description"] if description is None else require_text(description, "description")
    change = revised - old
    unit = int(line["unit_price_cents"])
    extra = None
    delta = 0
    if change > 0 and unit:
        extra = supplement(
            repo,
            actor=actor,
            source=bill,
            description=label,
            quantity=change,
            unit=unit,
            taxable=True,
        )
        delta = extra.total_cents
    elif change < 0 and unit:
        delta = -_reduce(repo, actor, line["id"], -change * unit, reason)
    day = db.clock.today().isoformat()
    result = {
        "invoice": bill.number,
        "line": position,
        "description": label,
        "quantity": revised,
        "day": day,
        "change_cents": delta,
        "supplement": extra.number if extra else None,
    }
    db.execute(
        """INSERT INTO line_corrections(id,line_id,corrected_on,quantity,description,
               supplement_id,reason) VALUES(?,?,?,?,?,?,?)""",
        (
            new_id("inv", clock=db.clock),
            line["id"],
            day,
            revised,
            label,
            extra.id if extra else None,
            reason,
        ),
    )
    repo.audit.record(
        actor=actor,
        action="invoice.correct",
        entity_type="invoice",
        entity_id=invoice_id,
        before={"quantity": old, "description": line["description"]},
        after={**result, "reason": reason},
    )
    return result
