"""The ceiling on what an account may owe before the next invoice is refused.

A credit limit is a decision the office makes about a client, so it is checked where
the client is asked to owe the money: issuing the invoice. The figure it is compared
against is the same exposure `report exposure` prints - what the invoices still ask
for on that day, less the money the ledger already holds - so an account that has
paid ahead is not stopped over money it has already handed over.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from specima.errors import RuleViolation, require_found
from specima.store.base import Database
from specima.store.exposure import exposure, exposure_for
from specima.store.money_days import as_of

if TYPE_CHECKING:
    from specima.store.billing import Invoice
    from specima.store.billing_contract import Billing


def credit_headroom(
    database: Database, *, at: str, only_breached: bool = False
) -> list[dict[str, Any]]:
    """Every account with a ceiling, what it owes on the day, and what is left of the ceiling.

    The ceiling is only visible where it is enforced - at the moment an invoice is refused - so
    an account close to its limit is invisible until the next invoice fails. This reads the same
    exposure the refusal reads, against the same ceiling, and says how much room is left before
    the office has to make a decision.

    An account with no ceiling is not listed: it has no headroom to report. A ceiling of zero is
    listed, because a zero ceiling is a stop, and a stop that has been breached is the first
    thing the credit controller wants to see.
    """
    limits = {
        str(row["code"]): int(str(row["credit_limit_cents"]))
        for row in as_of(
            database,
            at,
            "SELECT code, credit_limit_cents FROM clients WHERE credit_limit_cents IS NOT NULL",
        )
    }
    rows: list[dict[str, Any]] = []
    for row in exposure(database, at=at):
        code = str(row["client"])
        if code not in limits:
            continue
        limit = limits[code]
        used = int(row["exposure_cents"])
        over = max(used - limit, 0)
        if only_breached and over == 0:
            continue
        rows.append(
            {
                "client": code,
                "name": str(row["name"]),
                "limit_cents": limit,
                "exposure_cents": used,
                "headroom_cents": max(limit - used, 0),
                "over_cents": over,
                "used_bp": 10_000 if limit == 0 else used * 10_000 // limit,
                "state": "over" if over > 0 else ("at limit" if used == limit else "within"),
            }
        )
    rows.sort(key=lambda row: (-int(row["over_cents"]), -int(row["used_bp"]), str(row["client"])))
    return rows


def refuse_over_credit_limit(
    billing: Billing, *, invoice: Invoice, issued_on: str | None = None
) -> None:
    """Refuse an issue that would take the account past its agreed ceiling.

    The invoice being issued is still a draft at this point, so it is not part of what
    the account already owes: it is the amount about to be added. An account with no
    ceiling is not capped at zero, and a ceiling of zero is a real stop - it is how the
    office writes "send nothing more until this is paid".
    """
    client = require_found(
        billing.database.query_one(
            "SELECT code, credit_limit_cents FROM clients WHERE id = ?", (invoice.client_id,)
        ),
        "no such client",
        client_id=invoice.client_id,
    )
    if client["credit_limit_cents"] is None:
        return
    limit = int(str(client["credit_limit_cents"]))
    day = issued_on or invoice.issue_date
    current = exposure_for(billing.database, client_id=invoice.client_id, at=day)
    after = int(current["exposure_cents"]) + invoice.total_cents
    if after > limit:
        raise RuleViolation(
            "issuing this invoice would take the client past its credit limit. "
            f"Check report exposure --at {day} and payment unapplied "
            f"--client {client['code']} before retrying invoice issue {invoice.number}",
            client_code=str(client["code"]),
            credit_limit_cents=limit,
            exposure_cents=int(current["exposure_cents"]),
            invoice_cents=invoice.total_cents,
            over_by_cents=after - limit,
        )


def headroom(database: Database, *, client_code: str, at: str | None = None) -> dict[str, Any]:
    """What is left under one account's ceiling, and the exposure it is measured against.

    The same figures the issue check compares, asked before the invoice is built: an
    office about to send a month's billing can see which accounts have room and which
    will stop at the ceiling, without drafting anything. ``at`` defaults to the
    database's own day, which is the day an invoice issued now would carry.
    """
    day = at if at is not None else database.clock.today().isoformat()
    row = require_found(
        next(
            iter(
                as_of(
                    database,
                    day,
                    "SELECT id, code, credit_limit_cents FROM clients WHERE code = ?",
                    (client_code.strip().upper(),),
                )
            ),
            None,
        ),
        "no such client",
        code=client_code,
    )
    limit = None if row["credit_limit_cents"] is None else int(str(row["credit_limit_cents"]))
    exposure = int(exposure_for(database, client_id=str(row["id"]), at=day)["exposure_cents"])
    return {
        "client": str(row["code"]),
        "at": day,
        "credit_limit_cents": limit,
        "exposure_cents": exposure,
        "headroom_cents": None if limit is None else max(limit - exposure, 0),
    }
