"""Clients: the organisations that send samples and pay the invoices."""

from datetime import timedelta
from typing import Any

from specima.clock import parse_date
from specima.errors import DuplicateError, InputError, RuleViolation, require_found
from specima.ids import new_id, validate_id
from specima.records import Record, record
from specima.store.audit import AuditLog
from specima.store.base import Database, Repository
from specima.store.lookup import filtered_rows, row_by_code
from specima.store.validation import (
    clean_optional,
    require_identifier,
    require_int_in_range,
    require_text,
)

CLIENT_STATUSES = ("active", "on_hold", "closed")


@record
class Client(Record):
    """One client account."""

    id: str
    code: str
    name: str
    contact_email: str | None
    contact_phone: str | None
    tax_rate_bp: int
    payment_terms_days: int
    credit_limit_cents: int | None
    status: str


class ClientRepository(Repository):
    """Reads and writes clients, auditing every change."""

    def create(
        self,
        *,
        actor: str,
        code: str,
        name: str,
        contact_email: str | None = None,
        contact_phone: str | None = None,
        tax_rate_bp: int = 0,
        payment_terms_days: int = 30,
    ) -> Client:
        clean_code = require_identifier(code, "client code", minimum=2, maximum=16)
        clean_name = require_text(name, "client name")
        require_int_in_range(tax_rate_bp, "tax rate", minimum=0, maximum=10000)
        require_int_in_range(payment_terms_days, "payment terms", minimum=0, maximum=365)
        if self.by_code(clean_code) is not None:
            raise DuplicateError("a client with this code already exists", code=clean_code)
        client_id = new_id("clt", clock=self.database.clock)
        now = self.database.now_text()
        self.database.execute(
            """
            INSERT INTO clients (
                id, code, name, contact_email, contact_phone,
                tax_rate_bp, payment_terms_days, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                client_id,
                clean_code,
                clean_name,
                clean_optional(contact_email, "contact email"),
                clean_optional(contact_phone, "contact phone"),
                tax_rate_bp,
                payment_terms_days,
                now,
                now,
            ),
        )
        client = self.get(client_id)
        self.audit.record(
            actor=actor,
            action="client.create",
            entity_type="client",
            entity_id=client_id,
            after=client.as_dict(),
        )
        return client

    def get(self, client_id: str) -> Client:
        validate_id("clt", client_id)
        row = require_found(
            self.database.query_one("SELECT * FROM clients WHERE id = ?", (client_id,)),
            "no such client",
            client_id=client_id,
        )
        return _from_row(row)

    def update(
        self,
        *,
        actor: str,
        code: str,
        name: str | None = None,
        contact_email: str | None = None,
        contact_phone: str | None = None,
        tax_rate_bp: int | None = None,
        payment_terms_days: int | None = None,
    ) -> Client:
        """Change what the office keeps about a client, leaving the rest alone.

        The account code is not editable: it is what the client's samples and
        invoices carry, and renaming it would orphan them. Everything the billing
        reads can change, and the change is recorded with the values on both
        sides so a disputed invoice can be explained.
        """
        before = self.by_code_or_fail(code)
        if before.status == "closed":
            raise RuleViolation("a closed client cannot be changed", code=before.code)
        clean_name = before.name if name is None else require_text(name, "client name")
        clean_email = (
            before.contact_email
            if contact_email is None
            else clean_optional(contact_email, "contact email")
        )
        clean_phone = (
            before.contact_phone
            if contact_phone is None
            else clean_optional(contact_phone, "contact phone")
        )
        clean_tax = before.tax_rate_bp
        if tax_rate_bp is not None:
            require_int_in_range(tax_rate_bp, "tax rate", minimum=0, maximum=10000)
            clean_tax = tax_rate_bp
        clean_terms = before.payment_terms_days
        if payment_terms_days is not None:
            require_int_in_range(payment_terms_days, "payment terms", minimum=0, maximum=365)
            clean_terms = payment_terms_days
        self.database.execute(
            """
            UPDATE clients
            SET name = ?, contact_email = ?, contact_phone = ?,
                tax_rate_bp = ?, payment_terms_days = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                clean_name,
                clean_email,
                clean_phone,
                clean_tax,
                clean_terms,
                self.database.now_text(),
                before.id,
            ),
        )
        after = self.by_code_or_fail(before.code)
        self.audit.record(
            actor=actor,
            action="client.update",
            entity_type="client",
            entity_id=before.id,
            before=before.as_dict(),
            after=after.as_dict(),
        )
        return after

    def by_code_or_fail(self, code: str) -> Client:
        """One client by code, or the documented not-found error."""
        return require_found(self.by_code(code), "no such client", code=code)

    def by_code(self, code: str) -> Client | None:
        """One client by code, or ``None``; the code is read the way it is stored."""
        row = row_by_code(self.database, table="clients", code=code.strip().upper())
        return None if row is None else _from_row(row)

    def list(self, *, status: str | None = None) -> list[Client]:
        if status is not None and status not in CLIENT_STATUSES:
            raise InputError("unknown client status", status=status, known=list(CLIENT_STATUSES))
        rows = filtered_rows(
            self.database,
            table="clients",
            filters={} if status is None else {"status": status},
            order_by="client_code",
        )
        return [_from_row(row) for row in rows]

    def set_credit_limit(self, *, actor: str, code: str, cents: int | None) -> Client:
        """Put a ceiling on what an account may owe, or take the ceiling away.

        The ceiling is read against the exposure at the moment an invoice is issued, so
        it is about the money the client is being asked to owe, not the month's bill.
        ``None`` removes it; zero is a real limit and stops the next invoice, which is
        how the office writes a stop without closing the account.
        """
        client = self.by_code_or_fail(code)
        if cents is not None:
            require_int_in_range(cents, "credit limit", minimum=0, maximum=10**11)
        if client.credit_limit_cents == cents:
            return client
        self.database.execute(
            "UPDATE clients SET credit_limit_cents = ?, updated_at = ? WHERE id = ?",
            (cents, self.database.now_text(), client.id),
        )
        after = self.get(client.id)
        self.audit.record(
            actor=actor,
            action="client.credit_limit",
            entity_type="client",
            entity_id=client.id,
            before={"credit_limit_cents": client.credit_limit_cents},
            after={"credit_limit_cents": after.credit_limit_cents},
        )
        return after

    def set_status(self, *, actor: str, client_id: str, status: str) -> Client:
        if status not in CLIENT_STATUSES:
            raise InputError("unknown client status", status=status, known=list(CLIENT_STATUSES))
        before = self.get(client_id)
        if before.status == status:
            return before
        self.database.execute(
            "UPDATE clients SET status = ?, updated_at = ? WHERE id = ?",
            (status, self.database.now_text(), client_id),
        )
        after = self.get(client_id)
        self.audit.record(
            actor=actor,
            action="client.status",
            entity_type="client",
            entity_id=client_id,
            before={"status": before.status},
            after={"status": after.status},
        )
        return after


# What a client's status allows. A closed account takes nothing new; an account
# on hold is a credit stop, so it takes no new work but is still billed and quoted
# for what is already under way.
STATUS_REFUSALS: dict[str, dict[str, str]] = {
    "on_hold": {
        "work": "the client account is on hold and cannot take new work",
    },
    "closed": {
        "work": "the client account is closed and cannot take new work",
        "document": "the client account is closed and cannot be given new documents",
    },
}


def require_client_allows(database: Any, *, client_id: str, purpose: str) -> dict[str, Any]:
    """The client row, refusing when its status does not allow ``purpose``.

    One function answers "may this client be given this?" so ordering, quoting and
    invoicing cannot drift apart on what a status means. ``purpose`` is ``work``
    for new work, ``document`` for quotes and ``billing`` for completed work.
    """
    row = require_found(
        database.query_one("SELECT * FROM clients WHERE id = ?", (client_id,)),
        "no such client",
        client_id=client_id,
    )
    refusal = STATUS_REFUSALS.get(str(row["status"]), {}).get(purpose)
    if refusal is not None:
        raise RuleViolation(refusal, client_code=str(row["code"]), status=str(row["status"]))
    return dict(row)


def _from_row(row: Any) -> Client:
    return Client(
        id=row["id"],
        code=row["code"],
        name=row["name"],
        contact_email=row["contact_email"],
        contact_phone=row["contact_phone"],
        tax_rate_bp=row["tax_rate_bp"],
        payment_terms_days=row["payment_terms_days"],
        credit_limit_cents=None
        if row["credit_limit_cents"] is None
        else int(row["credit_limit_cents"]),
        status=row["status"],
    )


def redate_open_invoices(
    database: Database, *, actor: str, client_id: str, terms_days: int
) -> list[dict[str, Any]]:
    """Move the due date of every open invoice of one client to its issue date plus the terms.

    Changing a client's terms changes what the next invoice promises; an office that agrees
    new terms with a client usually means the invoices already out too, and there was no way
    to say that. This is that way: the due date is recomputed from the issue date the invoice
    carries and the new terms, and every invoice it moved is audited with both dates.

    A paid, void or draft invoice is left alone: a draft has not promised anything yet, and a
    settled one has nothing left to be due.
    """
    rows = database.query_all(
        """
        SELECT id, number, issue_date, due_date FROM invoices
        WHERE client_id = ? AND status IN ('issued', 'part_paid')
        ORDER BY issue_date, number
        """,
        (client_id,),
    )
    moved: list[dict[str, Any]] = []
    for row in rows:
        due = parse_date(str(row["issue_date"])) + timedelta(days=terms_days)
        if due.isoformat() == str(row["due_date"]):
            continue
        database.execute(
            "UPDATE invoices SET due_date = ?, updated_at = ? WHERE id = ?",
            (due.isoformat(), database.now_text(), str(row["id"])),
        )
        moved.append(
            {
                "invoice": str(row["number"]),
                "issue_date": str(row["issue_date"]),
                "from_due": str(row["due_date"]),
                "to_due": due.isoformat(),
            }
        )
        AuditLog(database).record(
            actor=actor,
            action="invoice.redate",
            entity_type="invoice",
            entity_id=str(row["id"]),
            before={"due_date": str(row["due_date"])},
            after={"due_date": due.isoformat(), "terms_days": terms_days},
        )
    return moved
