"""Billing every account for one period in a single pass.

At the end of a month the office runs the same invoice for every client, and doing that
one account at a time is how one gets missed. A single pass needs three rules to stay
honest: an account with nothing released in the period is skipped rather than given an
empty invoice, an account whose ceiling the invoice would pass keeps its draft instead of
stopping the run, and one account's refusal does not undo the others.

The preview reads the same draft the build does - `invoicing.draft_invoice` - so what the
clerk is shown before the run is what the run will write.
"""

from __future__ import annotations

from typing import Any

from specima.errors import RuleViolation
from specima.store.billing import BillingRepository
from specima.store.money_days import money_day
from specima.store.reports import day_window

ACCOUNTS = "SELECT id, code, name, status FROM clients ORDER BY code"


def _accounts(billing: BillingRepository) -> list[Any]:
    return billing.database.query_all(ACCOUNTS)


def preview_period(
    billing: BillingRepository, *, period_start: str, period_end: str, issue_date: str
) -> list[dict[str, Any]]:
    """What each account would be billed for the period, writing nothing.

    The period is read once here, so a reversed period or a malformed day is refused
    before any account is looked at.
    """
    start, end = day_window(period_start, period_end)
    rows: list[dict[str, Any]] = []
    for client in _accounts(billing):
        try:
            draft = billing.draft_invoice(
                client_id=str(client["id"]),
                period_start=start,
                period_end=end,
                issue_date=issue_date,
            )
        except RuleViolation as refused:
            rows.append(_row(client, note=str(refused)))
            continue
        rows.append(
            _row(
                client,
                lines=len(draft.lines),
                net_cents=draft.net_cents,
                tax_cents=draft.tax_cents,
                total_cents=draft.total_cents,
                status="would issue",
            )
        )
    return rows


def bill_period(
    billing: BillingRepository,
    *,
    actor: str,
    period_start: str,
    period_end: str,
    issue_date: str,
    issue: bool = True,
) -> list[dict[str, Any]]:
    """Build the period's invoice for every account, and issue it unless told not to.

    Each account is its own transaction: a client that refuses - nothing to bill, or a
    ceiling the invoice would pass - leaves its neighbours' invoices committed and keeps
    whatever was written for it. A draft left behind is deliberate, because the money is
    owed whether or not the office may ask for it today.
    """
    start, end = day_window(period_start, period_end)
    if issue:
        money_day(billing.database, issue_date, "an invoice issue")
    rows: list[dict[str, Any]] = []
    for client in _accounts(billing):
        client_id = str(client["id"])
        try:
            with billing.database.transaction():
                invoice = billing.build_invoice(
                    actor=actor,
                    client_id=client_id,
                    period_start=start,
                    period_end=end,
                    issue_date=issue_date,
                )
        except RuleViolation as refused:
            rows.append(_row(client, note=str(refused)))
            continue
        if not issue:
            rows.append(
                _row(
                    client,
                    invoice=invoice.number,
                    status=invoice.status,
                    total_cents=invoice.total_cents,
                )
            )
            continue
        try:
            with billing.database.transaction():
                billing.issue_invoice(actor=actor, invoice_id=invoice.id)
        except RuleViolation as refused:
            rows.append(
                _row(
                    client,
                    invoice=invoice.number,
                    status="draft",
                    total_cents=invoice.total_cents,
                    note=str(refused),
                )
            )
            continue
        rows.append(
            _row(
                client,
                invoice=invoice.number,
                status="issued",
                total_cents=invoice.total_cents,
            )
        )
    return rows


def _row(
    client: Any,
    *,
    invoice: str = "",
    status: str = "skipped",
    lines: int = 0,
    net_cents: int = 0,
    tax_cents: int = 0,
    total_cents: int = 0,
    note: str = "",
) -> dict[str, Any]:
    if client["status"] != "active":
        state = str(client["status"]).replace("_", " ")
        note = f"account {state}" + (f" - {note}" if note else "")
    return {
        "client": str(client["code"]),
        "name": str(client["name"]),
        "invoice": invoice,
        "status": status,
        "lines": lines,
        "net_cents": net_cents,
        "tax_cents": tax_cents,
        "total_cents": total_cents,
        "note": note,
    }
