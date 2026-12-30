"""The shape billing work needs from the billing repository.

A credit note, an invoice draft and a payment each take the repository as an
argument and use the same four members of it. The protocol lives here rather than
in any of the three, because the module that owns the repository imports all of
them: a shared contract cannot be defined by a module its users import.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Protocol

from specima.store.audit import AuditLog
from specima.store.base import Database

if TYPE_CHECKING:
    from specima.store.billing import Invoice

__all__ = ["Billing"]


class Billing(Protocol):
    """What a credit note, an invoice draft and a payment need from billing."""

    database: Database
    audit: AuditLog

    def get_invoice(self, invoice_id: str) -> Invoice: ...

    def _next_number(self, table: str, prefix: str, issued: date) -> str: ...

    def issue_invoice(
        self, *, actor: str, invoice_id: str, issued_on: str | None = None
    ) -> Invoice: ...
