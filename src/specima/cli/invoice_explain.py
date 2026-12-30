"""Reading one invoice's arithmetic out loud.

Its own module for the same reason the lines command has one: this is a read, and the commands that
move money stay in `cli/billing.py`. The answer is four sections - the header, what was charged,
what was credited and what was paid - and the balance at the end of them.
"""

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import command_scope
from specima.store.db import Database
from specima.store.invoice_explain import invoice_explain

LINE_COLUMNS = ("position", "kind", "description", "quantity", "amount_cents")
CREDIT_COLUMNS = ("number", "issued_on", "amount_cents", "reason")
PAYMENT_COLUMNS = ("reference", "received_on", "method", "amount_cents")


@click.command("explain")
@click.argument("number")
@command_scope(write=False)
def invoice_explain_command(ctx: click.Context, database: Database, number: str) -> None:
    """Why one invoice owes what it owes: the charges, the credits and the payments."""
    answer = invoice_explain(database, number=number)
    head = pair_lines(
        [
            ("invoice", answer["number"]),
            ("client", f"{answer['client']} {answer['client_name']}"),
            ("status", answer["status"]),
            ("issued", answer["issue_date"]),
            ("due", answer["due_date"]),
            ("net", f"{answer['net_cents']} cents"),
            ("tax", f"{answer['tax_cents']} cents at {answer['tax_rate_bp']} bp"),
            ("total", f"{answer['total_cents']} cents"),
        ]
    )
    text = "\n".join(
        [
            head,
            "",
            "charged",
            table(answer["lines"], LINE_COLUMNS, empty="nothing was charged"),
            "",
            "credited",
            table(answer["credits"], CREDIT_COLUMNS, empty="nothing was credited"),
            "",
            "paid",
            table(answer["payments"], PAYMENT_COLUMNS, empty="nothing was paid"),
            "",
            f"credited {answer['credited_cents']} cents, "
            f"paid {answer['settled_cents']} cents, "
            f"outstanding {answer['outstanding_cents']} cents",
        ]
    )
    emit_for(ctx, answer, text=text)
