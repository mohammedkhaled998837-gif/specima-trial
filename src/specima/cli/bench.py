"""Bench commands: ordered tests, runs and results."""

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import (
    command_scope,
    emit_record,
    require_found,
)
from specima.store.db import Database
from specima.store.hold_extensions import (
    decide_extension,
    extensions_for,
    request_extension,
)
from specima.store.reasons import last_reason
from specima.store.samples import SampleRepository
from specima.store.testing import TestRepository


@click.group()
def test() -> None:
    """Tests ordered on a sample."""


@test.command("order")
@click.argument("sample_code")
@click.option(
    "--method-analyte", "method_analyte_id", required=True, help="Identifier of the method analyte."
)
@click.option(
    "--rush", is_flag=True, help="Apply price set --rush-bp in basis points (5000 is 50%)."
)
@click.option("--aliquot", "aliquot_label", default=None, help="Aliquot the bench will use.")
@command_scope(write=True)
def test_order(
    ctx: click.Context,
    database: Database,
    sample_code: str,
    method_analyte_id: str,
    rush: bool,
    aliquot_label: str | None,
) -> None:
    """Order one analyte on a sample."""
    samples = SampleRepository(database)
    found = require_found(
        samples.by_code(sample_code.strip().upper()),
        "no such sample",
        code=sample_code,
    )
    with database.transaction():
        ordered = TestRepository(database).order_test(
            actor=ctx.obj["actor"],
            sample_id=found.id,
            method_analyte_id=method_analyte_id,
            rush=rush,
            aliquot_label=aliquot_label,
        )
    text = pair_lines(
        [
            ("id", ordered.id),
            ("sample", found.code),
            ("status", ordered.status),
            ("due", ordered.due_at),
            ("price", ordered.price_cents),
            ("aliquot", aliquot_label),
        ]
    )
    payload = ordered.as_dict()
    if rush and not database.scalar(
        "SELECT agreed_rush_bp FROM sample_tests WHERE id=?", (ordered.id,)
    ):
        payload["warning"] = (
            "No rush surcharge is in force for this client and test. "
            "Use price set --rush-bp to set one (5000 basis points is 50%)."
        )
        text += "\n" + payload["warning"]
    emit_for(ctx, payload, text=text)


@test.command("list")
@click.argument("sample_code", required=False)
@click.option(
    "--due-before",
    default=None,
    help="Only work due on or before this day (YYYY-MM-DD).",
)
@click.option("--status", default=None, help="Only tests in this state.")
@command_scope(write=False)
def test_list(
    ctx: click.Context,
    database: Database,
    sample_code: str | None,
    due_before: str | None,
    status: str | None,
) -> None:
    """List ordered tests, optionally for one sample, one day and one state."""
    sample_id = None
    if sample_code is not None:
        found = require_found(
            SampleRepository(database).by_code(sample_code.strip().upper()),
            "no such sample",
            code=sample_code,
        )
        sample_id = found.id
    tests = TestRepository(database).list_tests(
        sample_id=sample_id, status=status, due_before=due_before
    )
    rows = [
        {"id": item.id, "status": item.status, "due": item.due_at, "cents": item.price_cents}
        for item in tests
    ]
    emit_for(
        ctx,
        [item.as_dict() for item in tests],
        text=table(rows, ["id", "status", "due", "cents"], empty="no ordered tests"),
    )


@test.command("show")
@click.argument("test_id")
@command_scope(write=False)
def test_show(ctx: click.Context, database: Database, test_id: str) -> None:
    """Show one ordered test, and why it was cancelled or sent back when it was.

    A cancelled test keeps its row: the sample is here, the work will not happen, and the reason was
    written to the audit entry when it was cancelled. Printing the row without the reason left the
    operator reading the log to find out what happened, which is the same gap `invoice show` had for
    a voided invoice.
    """
    found = TestRepository(database).get_test(test_id)
    sample = SampleRepository(database).get(found.sample_id)
    lines = [
        ("id", found.id),
        ("sample", sample.code),
        ("status", found.status),
        ("ordered", found.ordered_at),
        ("due", found.due_at),
        ("price", f"{found.price_cents} cents"),
        ("rush", "yes" if found.rush else "no"),
    ]
    action = {"cancelled": "test.cancel", "scheduled": "test.requeue"}.get(found.status)
    if action is not None:
        reason = last_reason(database, action=action, entity_id=found.id)
        if reason is not None:
            lines.append(("reason", reason))
    emit_for(ctx, found.as_dict(), text=pair_lines(lines))


@test.command("requeue")
@click.argument("test_id")
@click.option("--reason", required=True, help="Why the test goes back to the worklist.")
@command_scope(write=True)
def test_requeue(ctx: click.Context, database: Database, test_id: str, reason: str) -> None:
    """Put a running test back on the worklist when its run stopped."""
    with database.transaction():
        requeued = TestRepository(database).requeue_test(
            actor=ctx.obj["actor"], test_id=test_id, reason=reason
        )
    emit_record(ctx, requeued, "id", "status")


@test.command("cancel")
@click.argument("test_id")
@click.option("--reason", required=True, help="Why the test will not be run.")
@command_scope(write=True)
def test_cancel(ctx: click.Context, database: Database, test_id: str, reason: str) -> None:
    """Cancel an ordered test that will not be run."""
    cancelled = TestRepository(database).cancel_test(
        actor=ctx.obj["actor"], test_id=test_id, reason=reason
    )
    emit_record(ctx, cancelled, "id", "status")


@test.command("extend-request")
@click.argument("test_id")
@click.option("--hours", required=True, type=int, help="Extra hours asked for (1-720).")
@click.option("--reason", required=True, help="Why the window cannot be met.")
@command_scope(write=True)
def test_extend_request(
    ctx: click.Context, database: Database, test_id: str, hours: int, reason: str
) -> None:
    """Ask for more time on an ordered test."""
    extension = request_extension(
        database, actor=ctx.obj["actor"], test_id=test_id, hours=hours, reason=reason
    )
    emit_record(ctx, extension, "id", "status", "requested_hours", "reason")


@test.command("extend-decide")
@click.argument("extension_id")
@click.option("--approve/--refuse", required=True, help="Grant the request or refuse it.")
@click.option("--note", default=None, help="What the decision rests on.")
@command_scope(write=True)
def test_extend_decide(
    ctx: click.Context, database: Database, extension_id: str, approve: bool, note: str | None
) -> None:
    """Grant or refuse a hold-time extension; a grant moves the due date."""
    decided = decide_extension(
        database,
        actor=ctx.obj["actor"],
        extension_id=extension_id,
        approve=approve,
        note=note,
    )
    emit_record(ctx, decided, "id", "status", "decided_by", "decision_note")


@test.command("extensions")
@click.argument("test_id")
@command_scope(write=False)
def test_extensions(ctx: click.Context, database: Database, test_id: str) -> None:
    """List the extension requests on one test."""
    rows = [extension.as_dict() for extension in extensions_for(database, test_id)]
    emit_for(
        ctx,
        rows,
        text=table(
            rows,
            ["requested_at", "requested_hours", "status", "decided_by", "reason"],
            empty="no extension requests",
        ),
    )
