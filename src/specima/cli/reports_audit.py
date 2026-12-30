"""The money audit: who changed what, in the order it happened.

Its own module for the same reason the other report commands have theirs: the audit
question is asked after something looks wrong, and it is not the question any of the money
reports answer.
"""

from typing import Any

from specima.cli.support import ReportSpec, window_report, with_client_as
from specima.store.audit_report import money_changes

AUDIT_COLUMNS = ("day", "actor", "action", "entity", "amount_cents")


def _total(rows: Any) -> str:
    named = sum(row["amount_cents"] or 0 for row in rows)
    return f"\n{len(rows)} entries, {named} cents named in them"


report_audit_money = window_report(
    ReportSpec(
        "audit-money",
        with_client_as(money_changes, "actor"),
        AUDIT_COLUMNS,
        "no money changed in this window",
        "Every money change recorded in a window, oldest first, with who made it.",
        "Write the list here as a delimited file for the auditor.",
        footer=_total,
        client_help="Only this person's changes.",
    )
)
