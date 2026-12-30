"""The people at a client, not just the billing address.

A client account holds one billing email and one phone, which is the right address for an invoice
and the wrong one for the call that has to happen today: a sample arrived unsealed, a result needs
a decision, a pickup has to be moved. The desk keeps those names beside the account instead of in
whoever's inbox, and marks the one to ring first.

A client may hold several contacts and at most one of them is primary. Adding the first contact
makes it primary, because a list with nobody to ring first is a list nobody uses.
"""

from specima.errors import DuplicateError, InputError
from specima.ids import new_id
from specima.records import Record, record
from specima.store.base import Repository
from specima.store.clients import ClientRepository
from specima.store.validation import clean_optional, require_text

CONTACT_COLUMNS = "id, client_id, name, role, email, phone, primary_flag"

CONTACT_SQL = f"""
    SELECT {CONTACT_COLUMNS}
    FROM client_contacts
    WHERE client_id = ?
    ORDER BY primary_flag DESC, name
"""


@record
class ClientContact(Record):
    """One person at a client account."""

    id: str
    client_id: str
    name: str
    role: str | None
    email: str | None
    phone: str | None
    primary_flag: int

    @property
    def primary(self) -> bool:
        """Whether this is the contact to ring first."""
        return self.primary_flag == 1


class ClientContactRepository(Repository):
    """Reads and writes the contacts of a client account."""

    def list_for(self, code: str) -> list[ClientContact]:
        """Every contact of one client, the primary first, then by name."""
        client = ClientRepository(self.database).by_code_or_fail(code)
        rows = self.database.query_all(CONTACT_SQL, (client.id,))
        return [ClientContact(**dict(row)) for row in rows]

    def add(
        self,
        *,
        actor: str,
        code: str,
        name: str,
        role: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        primary: bool = False,
    ) -> ClientContact:
        """Add one contact, refusing a name the account already carries."""
        client = ClientRepository(self.database).by_code_or_fail(code)
        clean_name = require_text(name, "contact name")
        existing = [contact.name for contact in self.list_for(client.code)]
        if clean_name in existing:
            raise DuplicateError("this client already has a contact by that name", name=clean_name)
        if not existing:
            primary = True
        contact_id = new_id("ctc", clock=self.database.clock)
        if primary:
            self._clear_primary(client.id)
        self.database.execute(
            """
            INSERT INTO client_contacts (
                id, client_id, name, role, email, phone, primary_flag, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                contact_id,
                client.id,
                clean_name,
                clean_optional(role, "contact role"),
                clean_optional(email, "contact email"),
                clean_optional(phone, "contact phone"),
                1 if primary else 0,
                self.database.now_text(),
            ),
        )
        added = self._get(contact_id)
        self.audit.record(
            actor=actor,
            action="client.contact.add",
            entity_type="client",
            entity_id=client.id,
            after=added.as_dict(),
        )
        return added

    def make_primary(self, *, actor: str, code: str, name: str) -> ClientContact:
        """Move the first-call mark to one contact of an account."""
        client = ClientRepository(self.database).by_code_or_fail(code)
        contact = self._by_name(client.id, name)
        self._clear_primary(client.id)
        self.database.execute(
            "UPDATE client_contacts SET primary_flag = 1 WHERE id = ?", (contact.id,)
        )
        promoted = self._get(contact.id)
        self.audit.record(
            actor=actor,
            action="client.contact.primary",
            entity_type="client",
            entity_id=client.id,
            before=contact.as_dict(),
            after=promoted.as_dict(),
        )
        return promoted

    def remove(self, *, actor: str, code: str, name: str) -> None:
        """Remove one contact; the account keeps the rest, primary or not."""
        client = ClientRepository(self.database).by_code_or_fail(code)
        contact = self._by_name(client.id, name)
        self.database.execute("DELETE FROM client_contacts WHERE id = ?", (contact.id,))
        self.audit.record(
            actor=actor,
            action="client.contact.remove",
            entity_type="client",
            entity_id=client.id,
            before=contact.as_dict(),
        )

    def _clear_primary(self, client_id: str) -> None:
        self.database.execute(
            "UPDATE client_contacts SET primary_flag = 0 WHERE client_id = ?", (client_id,)
        )

    def _by_name(self, client_id: str, name: str) -> ClientContact:
        clean_name = require_text(name, "contact name")
        rows = self.database.query_all(
            f"SELECT {CONTACT_COLUMNS} FROM client_contacts WHERE client_id = ? AND name = ?",
            (client_id, clean_name),
        )
        if not rows:
            raise InputError("this client has no contact by that name", name=clean_name)
        return ClientContact(**dict(rows[0]))

    def _get(self, contact_id: str) -> ClientContact:
        rows = self.database.query_all(
            f"SELECT {CONTACT_COLUMNS} FROM client_contacts WHERE id = ?", (contact_id,)
        )
        if not rows:
            raise InputError("this contact is not on file", contact=contact_id)
        return ClientContact(**dict(rows[0]))
