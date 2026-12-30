"""Database and installation commands: init, status, backup, verify, doctor."""

import os
from pathlib import Path
from typing import Any

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import (
    command_scope,
    handle_errors,
    open_database,
    require_schema,
    with_json,
)
from specima.store.books_check import check_books
from specima.store.db import Database
from specima.store.migrations import (
    applied_versions,
    apply_migrations,
    load_migrations,
    pending_migrations,
)
from specima.store.sqlident import REPORTABLE_TABLES, count_sql


@click.group()
def db() -> None:
    """Create and inspect the laboratory database."""


@db.command("init")
@click.pass_context
@with_json
@handle_errors
def db_init(ctx: click.Context) -> None:
    """Create the database and apply every schema migration."""
    database = open_database(ctx)
    try:
        applied = apply_migrations(database)
    finally:
        database.close()
    applied_names = [migration.filename for migration in applied]
    payload: dict[str, Any] = {
        "path": str(ctx.obj["db_path"]),
        "applied": applied_names,
        "version": len(load_migrations()),
    }
    text = pair_lines(
        [
            ("database", payload["path"]),
            ("version", payload["version"]),
            ("applied", ", ".join(applied_names) or "nothing to do"),
        ]
    )
    emit_for(ctx, payload, text=text)


@db.command("status")
@click.pass_context
@with_json
@handle_errors
def db_status(ctx: click.Context) -> None:
    """Report the schema version and how much data the database holds."""
    database = open_database(ctx)
    try:
        require_schema(database)
        versions = applied_versions(database)
        pending = [migration.filename for migration in pending_migrations(database)]
        counts = {
            name: database.scalar(count_sql(name, allowed=REPORTABLE_TABLES))
            for name in sorted(REPORTABLE_TABLES)
        }
    finally:
        database.close()
    payload = {"version": max(versions), "pending": pending, "counts": counts}
    text = pair_lines(
        [
            ("version", payload["version"]),
            ("pending", ", ".join(pending) or "nothing to apply"),
            *counts.items(),
        ]
    )
    emit_for(ctx, payload, text=text)


@db.command("backup")
@click.option(
    "--to",
    "target",
    required=True,
    type=click.Path(dir_okay=False, writable=True, path_type=Path),
    help="Path for the backup file.",
)
@command_scope(write=False)
def db_backup(ctx: click.Context, database: Database, target: Path) -> None:
    """Take a consistent copy of the database."""
    written = database.backup_to(target)
    emit_for(
        ctx,
        {"path": str(written)},
        text=pair_lines([("backup", str(written))]),
    )


@db.command("restore")
@click.option(
    "--from",
    "source",
    required=True,
    type=click.Path(exists=True, dir_okay=False, readable=True, path_type=Path),
    help="Backup file to restore from.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Replace a database that already holds data, keeping a copy of it first.",
)
# Not a transaction: SQLite's backup API writes into the connection itself and
# cannot do that while a transaction holds the file. The source is verified and the
# live database is copied aside before anything is replaced.
@command_scope(write=False)
def db_restore(ctx: click.Context, database: Database, source: Path, force: bool) -> None:
    """Replace the database with a verified backup."""
    safety = database.restore_from(source, allow_data=force)
    emit_for(
        ctx,
        {"restored": str(source), "kept": str(safety) if safety != source else None},
        text=pair_lines(
            [
                ("restored", str(source)),
                ("copy kept", str(safety) if safety != source else "-"),
            ]
        ),
    )


@db.command("verify")
@command_scope(write=False)
def db_verify(ctx: click.Context, database: Database) -> None:
    """Run the integrity check on the database."""
    verdict = database.integrity_check()
    emit_for(
        ctx,
        {"integrity": verdict},
        text=pair_lines([("integrity", verdict)]),
    )


@click.command("doctor")
@click.pass_context
@with_json
@handle_errors
def doctor(ctx: click.Context) -> None:
    """Check that this installation can do its job.

    This is the health check the container runs and the runbook asks an operator
    to run: it answers whether the database exists, is readable, has the current
    schema, and sits in a directory this process can write to.
    """
    checks: list[dict[str, Any]] = []
    path = Path(ctx.obj["db_path"])
    parent = path.parent
    writable = parent.exists() and os.access(parent, os.W_OK)
    checks.append({"check": "database directory", "ok": writable, "detail": str(parent)})
    exists = path.exists()
    checks.append({"check": "database file", "ok": exists, "detail": str(path)})
    schema_current = False
    if exists:
        database = open_database(ctx)
        try:
            applied = applied_versions(database)
            expected = [migration.version for migration in load_migrations()]
            schema_current = applied == expected
            checks.append(
                {
                    "check": "schema",
                    "ok": schema_current,
                    "detail": f"applied {applied} of {expected}",
                }
            )
            checks.append(
                {
                    "check": "integrity",
                    "ok": database.integrity_check() == "ok",
                    "detail": database.integrity_check(),
                }
            )
        finally:
            database.close()
    healthy = all(check["ok"] for check in checks)
    payload = {"healthy": healthy, "checks": checks}
    rows = [
        {"check": c["check"], "ok": "yes" if c["ok"] else "no", "detail": c["detail"]}
        for c in checks
    ]
    text = table(rows, ["check", "ok", "detail"])
    emit_for(ctx, payload, text=text)
    if not healthy:
        raise SystemExit(1)


@db.command("check-books")
@command_scope(write=False)
def db_check_books(ctx: click.Context, database: Database) -> None:
    """Check that the invoices, credits and payments add up."""
    rows = check_books(database)
    total = sum(int(row["findings"]) for row in rows)
    payload = {"clean": total == 0, "findings": total, "checks": rows}
    text = table(rows, ["check", "findings", "examples"])
    text += f"\n{total} finding{'s' if total != 1 else ''}"
    emit_for(ctx, payload, text=text)
    if total:
        raise SystemExit(1)
