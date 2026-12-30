"""Drafting an invoice from the work that was released in a period.

The invoice is built from the tests the laboratory actually released, priced by
the client's price list as it stood on the sample's collection date, with the
rush surcharge applied where the work was rushed. Nothing is billed twice: a
test that an earlier invoice already carried is skipped, so building the same
period twice produces the same invoice rather than a second charge.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from specima.clock import parse_date
from specima.errors import InputError, RuleViolation, require_found
from specima.ids import new_id
from specima.money import apply_basis_points
from specima.records import record
from specima.store.base import Database
from specima.store.billing_contract import Billing
from specima.store.clients import require_client_allows

if TYPE_CHECKING:  # the invoice record lives beside the repository that returns it
    from specima.store.billing import Invoice


@record
class InvoiceDraft:
    """What an invoice for a period would say, before anything is written."""

    client_code: str
    client_name: str
    period_start: str
    period_end: str
    issue_date: str
    due_date: str
    net_cents: int
    tax_rate_bp: int
    tax_cents: int
    total_cents: int
    lines: tuple[tuple[str, int], ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "client": self.client_code,
            "client_name": self.client_name,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "issue_date": self.issue_date,
            "due_date": self.due_date,
            "net_cents": self.net_cents,
            "tax_rate_bp": self.tax_rate_bp,
            "tax_cents": self.tax_cents,
            "total_cents": self.total_cents,
            "lines": [
                {"sample_test_id": test, "amount_cents": amount} for test, amount in self.lines
            ],
        }


def draft_invoice(
    invoices: Billing,
    *,
    client_id: str,
    period_start: str,
    period_end: str,
    issue_date: str,
) -> InvoiceDraft:
    """Work out the invoice for a period without writing anything.

    The preview and the build read the same draft, so what a clerk is shown is
    what the invoice will say; there is no second calculation to drift.
    """
    client = require_client_allows(invoices.database, client_id=client_id, purpose="document")
    start = parse_date(period_start)
    end = parse_date(period_end)
    if end < start:
        raise InputError("the billing period ends before it starts")
    issued = parse_date(issue_date)
    rows = invoices.database.query_all(
        """
        SELECT st.id AS id, st.price_cents AS price_cents, st.rush AS rush,
               coalesce(pli.rush_surcharge_bp, 0) AS rush_bp
        FROM sample_tests st
        JOIN samples s ON s.id = st.sample_id
        JOIN results r ON r.sample_test_id = st.id
        -- The first release earned the fee, also while a correction is being checked.
        JOIN audit_entries released ON released.rowid = (
            SELECT a.rowid FROM audit_entries a
            WHERE a.entity_type = 'result' AND a.entity_id = r.id
              AND a.action = 'result.release'
            ORDER BY a.at, a.rowid LIMIT 1
        )
        JOIN method_analytes ma ON ma.id = st.method_analyte_id
        LEFT JOIN price_lists pl
               ON pl.client_id = s.client_id
              AND pl.effective_from <= ?
              AND (pl.effective_to IS NULL OR pl.effective_to >= ?)
        LEFT JOIN price_list_items pli
               ON pli.price_list_id = pl.id
              AND pli.method_analyte_id = ma.id
        WHERE s.client_id = ? AND st.status = 'released'
          AND substr(released.at, 1, 10) BETWEEN ? AND ?
          AND NOT EXISTS (
              SELECT 1
              FROM invoice_lines il
              JOIN invoices carried ON carried.id = il.invoice_id
              WHERE il.sample_test_id = st.id AND carried.status <> 'void'
          )
        ORDER BY released.at, st.id
        """,
        (issued.isoformat(), issued.isoformat(), client_id, start.isoformat(), end.isoformat()),
    )
    if not rows:
        raise RuleViolation(
            "nothing released in this period to invoice",
            client_id=client_id,
            period_start=start.isoformat(),
            period_end=end.isoformat(),
        )
    lines = tuple(
        (
            str(row["id"]),
            _line_amount(int(row["price_cents"]), bool(row["rush"]), int(row["rush_bp"])),
        )
        for row in rows
    )
    net = sum(amount for _, amount in lines)
    tax = apply_basis_points(net, int(client["tax_rate_bp"]))
    return InvoiceDraft(
        client_code=str(client["code"]),
        client_name=str(client["name"]),
        period_start=start.isoformat(),
        period_end=end.isoformat(),
        issue_date=issued.isoformat(),
        due_date=(issued + timedelta(days=int(client["payment_terms_days"]))).isoformat(),
        net_cents=net,
        tax_rate_bp=int(client["tax_rate_bp"]),
        tax_cents=tax,
        total_cents=net + tax,
        lines=lines,
    )


def build_invoice(
    invoices: Billing,
    *,
    actor: str,
    client_id: str,
    period_start: str,
    period_end: str,
    issue_date: str,
) -> Invoice:
    """Draft an invoice for every released test the client had in the period."""
    draft = draft_invoice(
        invoices,
        client_id=client_id,
        period_start=period_start,
        period_end=period_end,
        issue_date=issue_date,
    )
    net, tax, total = draft.net_cents, draft.tax_cents, draft.total_cents
    lines = list(draft.lines)
    invoice_id = new_id("inv", clock=invoices.database.clock)
    number = invoices._next_number("invoices", "INV", parse_date(draft.issue_date))
    now = invoices.database.now_text()
    invoices.database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date,
            due_date, net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (
            invoice_id,
            number,
            client_id,
            draft.period_start,
            draft.period_end,
            draft.issue_date,
            draft.due_date,
            net,
            draft.tax_rate_bp,
            tax,
            total,
            now,
            now,
        ),
    )
    for position, (test_id, amount) in enumerate(lines, start=1):
        invoices.database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, sample_test_id,
                quantity, unit_price_cents, amount_cents
            ) VALUES (?, ?, ?, 'test', ?, ?, 1, ?, ?)
            """,
            (
                new_id("inv", clock=invoices.database.clock),
                invoice_id,
                position,
                f"Released test {test_id}",
                test_id,
                amount,
                amount,
            ),
        )
    invoice = invoices.get_invoice(invoice_id)
    invoices.audit.record(
        actor=actor,
        action="invoice.build",
        entity_type="invoice",
        entity_id=invoice_id,
        after=invoice.as_dict(),
    )
    return invoice


def _line_amount(price_cents: int, rush: bool, surcharge_bp: int) -> int:
    """The charge for one test: its price plus the rush surcharge when it was rushed."""
    if not rush or surcharge_bp <= 0:
        return price_cents
    return price_cents + apply_basis_points(price_cents, surcharge_bp)


def redated(database: Database, *, invoice: Invoice, issued_on: str) -> tuple[str, str]:
    """The issue date and the due date an invoice carries when it is sent on a given day.

    The due date moves with the issue date, because the client's terms run from the day the
    document says - an invoice re-dated to the 3rd is due on the 3rd plus the terms, not on
    the day the clerk first built it. A day in the future is refused: an invoice dated
    tomorrow is overdue before it was sent.
    """
    client = require_found(
        database.query_one(
            "SELECT payment_terms_days FROM clients WHERE id = ?", (invoice.client_id,)
        ),
        "no such client",
        client_id=invoice.client_id,
    )
    day = parse_date(issued_on)
    today = parse_date(database.now_text()[:10])
    if day > today:
        raise InputError(
            "an invoice cannot be issued in the future",
            invoice=invoice.number,
            issued_on=day.isoformat(),
            today=today.isoformat(),
        )
    due = day + timedelta(days=int(str(client["payment_terms_days"])))
    return day.isoformat(), due.isoformat()


def late_fee_invoice(
    invoices: Billing,
    *,
    actor: str,
    invoice_id: str,
    as_of: str,
    rate_bp: int,
) -> Invoice:
    """Charge simple interest on what an overdue invoice still owes, as its own document.

    A late fee is not a line added to a document the client already has: it is a new invoice
    with its own number, its own issue date and its own due date, which is what an accountant
    can point at when the client asks what the charge is for. The interest is simple - the
    balance still owed, times the annual rate in basis points, times the days the invoice is
    late, over a year - so a fee cannot compound on a fee that has not been charged yet.

    The new invoice is a draft until it is issued, so the account's credit ceiling is checked
    by the same rule every other invoice passes through.
    """
    if isinstance(rate_bp, bool) or not isinstance(rate_bp, int):
        raise InputError("a rate must be whole basis points", rate_bp=rate_bp)
    if rate_bp <= 0 or rate_bp > 10_000:
        raise InputError(
            "the annual rate must be between 0 and 10000 basis points", rate_bp=rate_bp
        )
    invoice = invoices.get_invoice(invoice_id)
    if invoice.status not in ("issued", "part_paid"):
        raise RuleViolation(
            "only an open invoice can be charged a late fee",
            invoice=invoice.number,
            status=invoice.status,
        )
    owed = invoice.outstanding_cents
    if owed <= 0:
        raise RuleViolation(
            "this invoice owes nothing to charge interest on", invoice=invoice.number
        )
    day = parse_date(as_of)
    due = parse_date(invoice.due_date)
    late = (day - due).days
    if late <= 0:
        raise RuleViolation(
            "the invoice is not late yet", invoice=invoice.number, due_date=invoice.due_date
        )
    fee = owed * rate_bp * late // (10_000 * 365)
    if fee <= 0:
        raise RuleViolation(
            "the interest rounds to nothing at this balance",
            invoice=invoice.number,
            outstanding_cents=owed,
            days_late=late,
        )
    client = require_found(
        invoices.database.query_one(
            "SELECT tax_rate_bp, payment_terms_days FROM clients WHERE id = ?",
            (invoice.client_id,),
        ),
        "no such client",
        client_id=invoice.client_id,
    )
    rate = int(str(client["tax_rate_bp"]))
    tax = apply_basis_points(fee, rate)
    fee_id = new_id("inv", clock=invoices.database.clock)
    number = invoices._next_number("invoices", "INV", day)
    now = invoices.database.now_text()
    due_date = day + timedelta(days=int(str(client["payment_terms_days"])))
    invoices.database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date,
            due_date, net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (
            fee_id,
            number,
            invoice.client_id,
            day.isoformat(),
            day.isoformat(),
            day.isoformat(),
            due_date.isoformat(),
            fee,
            rate,
            tax,
            fee + tax,
            now,
            now,
        ),
    )
    invoices.database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id,
            quantity, unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'surcharge', ?, NULL, 1, ?, ?)
        """,
        (
            new_id("inv", clock=invoices.database.clock),
            fee_id,
            f"Late payment interest on {invoice.number}: {late} days at"
            f" {rate_bp / 100:.2f}% a year",
            fee,
            fee,
        ),
    )
    invoices.audit.record(
        actor=actor,
        action="invoice.late_fee",
        entity_type="invoice",
        entity_id=fee_id,
        after={
            "charged_for": invoice.number,
            "days_late": late,
            "rate_bp": rate_bp,
            "amount_cents": fee,
            "total_cents": fee + tax,
        },
    )
    return invoices.get_invoice(fee_id)


def reissue(invoices: Billing, *, actor: str, invoice_id: str, issued_on: str) -> Invoice:
    """Raise a replacement for a voided invoice, with the same lines and a new number.

    A voided invoice is a document the client was told to ignore, and the work it covered still
    needs a document. Retyping its lines is how a reissue goes out with one line missing, so this
    copies the lines exactly - position, kind, description, quantity and price - and prices the
    replacement from them, keeping the client's tax rate at the moment of the reissue.

    Only a voided invoice is reissued: an open one is corrected by crediting it, and a paid one is
    history. The replacement is a draft until it is issued, so it passes the credit ceiling the same
    way every other invoice does.

    A voided invoice is replaced once. The replacement names the document it stands in for and a
    unique index holds one per source, the same way `invoices_one_per_quote` holds one invoice per
    quote: reissuing the same voided invoice a second time would bill the client twice for work
    that was done once.
    """
    source = invoices.get_invoice(invoice_id)
    if source.status != "void":
        raise RuleViolation(
            "only a voided invoice is reissued", invoice=source.number, status=source.status
        )
    already = invoices.database.query_one(
        "SELECT number FROM invoices WHERE reissued_from_id = ?", (invoice_id,)
    )
    if already is not None:
        raise RuleViolation(
            "this invoice has already been reissued",
            invoice=source.number,
            replacement=str(already["number"]),
        )
    row = invoices.database.query_one(
        "SELECT period_start, period_end, tax_rate_bp FROM invoices WHERE id = ?", (invoice_id,)
    )
    lines = invoices.database.query_all(
        """
        SELECT position, kind, description, sample_test_id, quantity, unit_price_cents, amount_cents
        FROM invoice_lines WHERE invoice_id = ? ORDER BY position
        """,
        (invoice_id,),
    )
    if not lines:
        raise RuleViolation(
            "a voided invoice with no lines has nothing to reissue", invoice=source.number
        )
    client = require_client_allows(
        invoices.database, client_id=source.client_id, purpose="document"
    )
    rate = int(str(row["tax_rate_bp"])) if row is not None else source.tax_rate_bp
    net = sum(int(str(line["amount_cents"])) for line in lines)
    tax = apply_basis_points(net, rate)
    day = parse_date(issued_on)
    due = day + timedelta(days=int(str(client["payment_terms_days"])))
    replacement = new_id("inv", clock=invoices.database.clock)
    number = invoices._next_number("invoices", "INV", day)
    now = invoices.database.now_text()
    invoices.database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date,
            due_date, net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents,
            created_at, updated_at, reissued_from_id
        ) VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        """,
        (
            replacement,
            number,
            source.client_id,
            str(row["period_start"]) if row is not None else day.isoformat(),
            str(row["period_end"]) if row is not None else day.isoformat(),
            day.isoformat(),
            due.isoformat(),
            net,
            rate,
            tax,
            net + tax,
            now,
            now,
            invoice_id,
        ),
    )
    for line in lines:
        invoices.database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, sample_test_id, quantity,
                unit_price_cents, amount_cents
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("inv", clock=invoices.database.clock),
                replacement,
                int(str(line["position"])),
                str(line["kind"]),
                str(line["description"]),
                line["sample_test_id"],
                int(str(line["quantity"])),
                int(str(line["unit_price_cents"])),
                int(str(line["amount_cents"])),
            ),
        )
    invoices.audit.record(
        actor=actor,
        action="invoice.reissue",
        entity_type="invoice",
        entity_id=replacement,
        before={"reissued_from": source.number},
        after={"number": number, "net_cents": net, "total_cents": net + tax},
    )
    return invoices.issue_invoice(actor=actor, invoice_id=replacement, issued_on=day.isoformat())
