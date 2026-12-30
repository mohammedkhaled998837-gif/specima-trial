"""The end of a sample's life: archiving it and disposing of it.

Its own module because these two commands move a sample out of the working set
rather than through it, they are the only pair that share the `advance_status`
call, and `cli/samples.py` was past the size a reader holds. They attach to the
`sample` group defined beside them.
"""

import click

from specima.cli.samples import sample
from specima.cli.support import command_scope, emit_record, require_found
from specima.store.custody import CustodyRepository
from specima.store.db import Database
from specima.store.samples import SampleRepository


@sample.command("verify")
@click.argument("code")
@click.option("--by", "signer", required=True, help="Who checked the values.")
@command_scope(write=True)
def sample_verify(ctx: click.Context, database: Database, code: str, signer: str) -> None:
    """Record that a person checked the values on a resulted sample."""
    samples = SampleRepository(database)
    found = require_found(samples.by_code(code.strip().upper()), "no such sample", code=code)
    with database.transaction():
        verified = samples.verify_sample(actor=ctx.obj["actor"], sample_id=found.id, by=signer)
    emit_record(ctx, verified, "code", "status")


@sample.command("release")
@click.argument("code")
@click.option("--by", "signer", required=True, help="Who released the sample.")
@command_scope(write=True)
def sample_release(ctx: click.Context, database: Database, code: str, signer: str) -> None:
    """Release a verified sample: its report may go to the client."""
    samples = SampleRepository(database)
    found = require_found(samples.by_code(code.strip().upper()), "no such sample", code=code)
    with database.transaction():
        released = samples.release_sample(actor=ctx.obj["actor"], sample_id=found.id, by=signer)
    emit_record(ctx, released, "code", "status")


@sample.command("archive")
@click.argument("code")
@command_scope(write=True)
def sample_archive(ctx: click.Context, database: Database, code: str) -> None:
    """Archive a released sample."""
    samples = SampleRepository(database)
    found = samples.by_code_or_fail(code)
    with database.transaction():
        archived = samples.advance_status(
            actor=ctx.obj["actor"], sample_id=found.id, action="archive"
        )
    emit_record(ctx, archived, "code", "status")


@sample.command("dispose")
@click.argument("code")
@command_scope(write=True)
def sample_dispose(ctx: click.Context, database: Database, code: str) -> None:
    """Record that a sample has been disposed of."""
    samples = SampleRepository(database)
    found = samples.by_code_or_fail(code)
    with database.transaction():
        disposed = samples.advance_status(
            actor=ctx.obj["actor"], sample_id=found.id, action="dispose"
        )
        CustodyRepository(database).add_custody(
            actor=ctx.obj["actor"],
            sample_id=found.id,
            action="disposed",
            at=disposed.received_at or disposed.collected_at,
            note="sample disposed",
        )
    emit_record(ctx, disposed, "code", "status")
