"""Shared CLI plumbing: error mapping, JSON switch and database opening."""

import functools
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypeVar, cast

import click

from specima.cli.render import emit, emit_for, pair_lines, table
from specima.clock import SystemClock
from specima.errors import ConfigError, InputError, NotFoundError, SpecimaError, require_found
from specima.logging import get_logger, log_command
from specima.store.db import Database
from specima.store.files import as_csv
from specima.store.migrations import applied_versions, pending_migrations
from specima.telemetry import report_exception

F = TypeVar("F", bound=Callable[..., Any])


def _command_name(context: click.Context) -> str:
    """The command's own name, without whatever launched it.

    click builds ``command_path`` from the program name it was given, and that
    name is different for every way the CLI is started: ``specima quote show``
    from the console script, ``python -m specima.cli.main quote show`` from the
    module, ``main quote show`` under the test runner. The program name is the
    root command's ``info_name``, so removing it leaves the command path a log
    record and a metric can group by, whatever launched the process.
    """
    root = context.find_root().info_name or ""
    path = context.command_path
    if root and path.startswith(f"{root} "):
        return path[len(root) + 1 :]
    return path


def handle_errors(function: F) -> F:
    """Turn a domain error into its exit status and a one-line message."""

    @functools.wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        command = click.get_current_context(silent=True)
        name = function.__name__ if command is None else _command_name(command)
        try:
            result = function(*args, **kwargs)
        except SpecimaError as error:
            log_command(get_logger("specima.cli"), command=name, outcome="error", code=error.code)
            if _json_requested(kwargs):
                emit(error.to_dict(), as_json=True)
            else:
                click.echo(str(error), err=True)
            raise SystemExit(error.exit_status) from None
        except Exception as error:
            report_exception(error, command=name)
            raise
        log_command(get_logger("specima.cli"), command=name, outcome="ok")
        return result

    return wrapper  # type: ignore[return-value]


def _json_requested(kwargs: dict[str, Any]) -> bool:
    if kwargs.get("as_json"):
        return True
    context = click.get_current_context(silent=True)
    return bool(context is not None and context.obj and context.obj.get("as_json"))


def with_json(function: F) -> F:
    """Let ``--json`` be given on the command as well as on the group."""

    def callback(ctx: click.Context, _param: click.Parameter, value: bool) -> bool:
        if value and ctx.obj is not None:
            ctx.obj["as_json"] = True
        return value

    return click.option(
        "--json",
        "as_json",
        is_flag=True,
        expose_value=False,
        callback=callback,
        help="Emit JSON instead of text.",
    )(function)


def require_schema(database: Database) -> None:
    if not applied_versions(database):
        raise ConfigError(
            "database is not initialised",
            path=str(database.path),
            hint="run: specima db init",
        )


def require_current_schema(database: Database) -> None:
    """Refuse a file from an earlier release before a missing table or an old check does."""
    pending = pending_migrations(database)
    if pending:
        raise ConfigError(
            "this database was made by an earlier version. Copy it with specima db backup, "
            "then run specima db init. Your records are kept",
            path=str(database.path),
            pending=len(pending),
        )


@contextmanager
def database_scope(ctx: click.Context) -> Iterator[Database]:
    """Open the database, require the schema, and always close it."""
    database = open_database(ctx)
    try:
        require_schema(database)
        group = ctx.parent.info_name if ctx.parent else None
        if group != "db":
            require_current_schema(database)
        if group in ("invoice", "payment", "report") and database.scalar(
            "SELECT 1 FROM sqlite_master WHERE name='money_movements'"
        ):
            missing = database.scalar(
                "SELECT count(*) FROM (SELECT id FROM invoices WHERE status='void'"
                " AND (voided_on IS NULL OR voided_draft IS NULL) UNION ALL"
                " SELECT id FROM payments WHERE status='reversed' AND reversed_on IS NULL)"
            )
            if missing:
                click.echo(
                    f"Warning: {missing} voids or reversals lack audit dates or prior "
                    "status. Undated documents are excluded from dated totals.",
                    err=True,
                )
            unsupported = database.scalar(
                "SELECT count(*) FROM invoices i WHERE i.paid_cents>0 AND NOT EXISTS"
                " (SELECT 1 FROM payment_allocations a WHERE a.invoice_id=i.id)"
            )
            if unsupported:
                click.echo(
                    f"Warning: {unsupported} paid balances have no allocation history. "
                    "Balances retain the amount. No receipt dated. Run db check-books.",
                    err=True,
                )
        yield database
    finally:
        database.close()


def open_database(ctx: click.Context) -> Database:
    path = ctx.obj["db_path"]
    return Database(path if isinstance(path, Path) else Path(path), SystemClock()).open()


__all__ = [
    "database_scope",
    "handle_errors",
    "open_database",
    "require_found",
    "require_schema",
    "with_json",
]


def emit_import_summary(ctx: click.Context, summary: Any) -> None:
    """Report an import the same way everywhere: counts, then the exit status."""
    emit_for(
        ctx,
        summary.as_dict(),
        text=table(
            [{"imported": len(summary.imported), "failed": len(summary.failed)}],
            ["imported", "failed"],
        ),
    )
    if not summary.complete:
        raise SystemExit(1)


def import_from_file(
    ctx: click.Context,
    source: Path,
    importer: Callable[..., Any],
) -> None:
    """Read a delimited file, run the importer on it, report what it did.

    A file that is not UTF-8 text is a wrong file, not a crash: handing a database or
    an image to `sample import` used to raise UnicodeDecodeError out of the read, which
    the crash handler caught and reported as an internal failure. It is a refusal with
    a reason now, and the exit code says the input was wrong.
    """
    try:
        text = source.read_text(encoding="utf-8")
    except UnicodeDecodeError as unreadable:
        raise InputError(
            "the file is not UTF-8 text", path=str(source), byte=unreadable.start
        ) from unreadable
    with database_scope(ctx) as database:
        summary = importer(database, actor=ctx.obj["actor"], text=text)
    emit_import_summary(ctx, summary)


_ID_PREFIXES = {"invoice": "inv_", "payment": "pay_", "quote": "qte_"}
_DOCUMENT_LOOKUPS = {
    "invoice": "SELECT id FROM invoices WHERE id=? OR number=? ORDER BY id=? DESC LIMIT 1",
    "payment": "SELECT id FROM payments WHERE id=? OR reference=? ORDER BY id=? DESC LIMIT 1",
    "quote": "SELECT id FROM quotes WHERE id=? OR number=? ORDER BY id=? DESC LIMIT 1",
}


def document_id(database: Database, kind: str, value: str) -> str:
    """Prefer an exact internal ID if it also occurs as a payment reference."""
    found = database.scalar(_DOCUMENT_LOOKUPS[kind], (value, value, value))
    if found is not None:
        return str(found)
    # Internal IDs still go through each service's validation in its usual order.
    if value.startswith(_ID_PREFIXES[kind]):
        return value
    raise NotFoundError(f"no such {kind}: {value}", reference=value)


def with_database(write: bool = True) -> Callable[[F], F]:
    """Open the database for one command and hand it to the body.

    Every command does the same thing before its own work: open the database the
    group options point at and run in a transaction, so a failure leaves nothing
    half-written. The transaction is the default because forgetting it is a
    silent defect and taking it on a read costs one lock: a command that only
    reads may pass ``write=False`` to say so out loud.
    """

    def decorate(function: F) -> F:
        @functools.wraps(function)
        def wrapper(ctx: click.Context, *args: Any, **kwargs: Any) -> Any:
            with database_scope(ctx) as database:
                for kind in _DOCUMENT_LOOKUPS:
                    key = kind + "_id"
                    if value := kwargs.get(key):
                        kwargs[key] = document_id(database, kind, value)
                if write:
                    with database.transaction():
                        return function(ctx, database, *args, **kwargs)
                return function(ctx, database, *args, **kwargs)

        return cast(F, wrapper)

    return decorate


def command_scope(write: bool = True) -> Callable[[F], F]:
    """The stack every command wears: context, output mode, errors, database.

    A command that parses its arguments and then does its work needs four things
    in a fixed order: the click context, the ``--json`` switch, the error mapping
    that turns a domain failure into its exit status, and the database. Declaring
    them once means the order cannot drift between commands and a new command
    cannot quietly forget the transaction: writing is the default and a
    read-only command says ``write=False`` on purpose.
    """

    def decorate(function: F) -> F:
        wrapped = with_database(write=write)(function)
        wrapped = handle_errors(wrapped)
        wrapped = with_json(wrapped)
        return cast(F, click.pass_context(wrapped))

    return decorate


def emit_table(
    ctx: click.Context,
    rows: Sequence[Mapping[str, Any]],
    columns: Sequence[str],
    *,
    target: Path | None = None,
    empty: str = "nothing to report",
) -> None:
    """Report a table: to the terminal, or to a delimited file when asked.

    The reports that a client or an accountant asks for are the same table in two
    places. Keeping the choice in one function means the file and the screen
    always carry the same columns in the same order.
    """
    if target is not None:
        target.write_text(as_csv(rows, columns), encoding="utf-8")
        click.echo(f"wrote {len(rows)} rows to {target}")
        return
    emit_for(ctx, rows, text=table(rows, columns, empty=empty))


def split_period(period: str) -> tuple[str, str]:
    """Split ``START..END`` into its two dates, refusing anything else.

    The billing commands take a period as one argument so a caller cannot pass a
    start without an end. Reading it in one place means the preview and the build
    cannot disagree about what the operator asked for.
    """
    start, _, end = period.partition("..")
    if not end:
        raise InputError("the period must be written as START..END", value=period)
    return start, end


def emit_record(ctx: click.Context, record: Any, *fields: str) -> None:
    """Emit a record as JSON and as a two-column text block, field by field.

    The commands all end the same way: the record as a whole for ``--json`` and
    the handful of fields an operator reads for the terminal. Naming the fields
    once means the text and the JSON cannot disagree about which value is which.
    """
    emit_for(
        ctx,
        record.as_dict(),
        text=pair_lines([(field.replace("_", " "), getattr(record, field)) for field in fields]),
    )


def report_table(
    ctx: click.Context,
    rows: Sequence[Mapping[str, Any]],
    columns: Sequence[str],
    *,
    target: Path | None = None,
    empty: str = "nothing to report",
    footer: Callable[[Sequence[Mapping[str, Any]]], str] | None = None,
) -> None:
    """Report a table to the screen or to a file, with a total under it.

    Every report command answers the same way - a table, or the same table written to a
    delimited file, with one line of totals beneath it - and each was carrying its own copy
    of that shape. The shape is here once: the command passes its columns, its empty
    message and a function that builds the total from the rows, which is the only part that
    differs between them.
    """
    if target is not None:
        emit_table(ctx, rows, columns, target=target, empty=empty)
        return
    text = table(rows, columns, empty=empty)
    if footer is not None and rows:
        text += footer(rows)
    emit_for(ctx, rows, text=text)


Footer = Callable[[Sequence[Mapping[str, Any]]], str]


def summed_footer(field: str, label: str, unit: str | None = None) -> Footer:
    """A total line that adds one column of a report and says what it was added over.

    Every report ends with the same sentence shape - one figure from the rows, sometimes
    with how many rows it came from - so the shape is built here and each command passes
    the column, the words for it and the thing it was counted over.
    """

    def footer(rows: Sequence[Mapping[str, Any]]) -> str:
        total = sum(row[field] for row in rows)
        if unit is None:
            return f"\n{label} {total}"
        return f"\n{label} {total} across {len(rows)} {unit}"

    return footer


def largest_share_footer(unit: str) -> Footer:
    """A closing line naming the biggest share in a report that already carries basis points.

    The concentration, mix and credit-reason reports all answer "how uneven is this", and all
    three used to carry their own copy of the same sentence. One copy lives here; each command
    passes only the word for what the shares were counted over.
    """

    def footer(rows: Sequence[Mapping[str, Any]]) -> str:
        shares = [int(row["share_bp"]) for row in rows]
        return f"\n{len(shares)} {unit}, the largest at {max(shares, default=0)} bp of the window"

    return footer


def out_option(help_text: str) -> Callable[[F], F]:
    """The ``--out PATH`` a report offers when it can be written to a file.

    Every report that a person carries away - to a client, to an accountant, to the bank -
    offers the same option with the same type, and only the sentence explaining it differs.
    That sentence is the argument, so the option is written once here.
    """
    return click.option(
        "--out",
        "target",
        default=None,
        type=click.Path(dir_okay=False, path_type=Path),
        help=help_text,
    )


Loader = Callable[..., Sequence[Mapping[str, Any]]]


class ReportSpec:
    """One report command, described rather than written out.

    Fourteen report commands were the same twelve lines: a click signature, the two date
    options, the client option, the output option, a loader call and a table with a total.
    The parts that actually differ are the name, the loader, the columns, the empty message,
    the one-line summary, the help for ``--out`` and the total. Those are here; the rest is
    built once, below.
    """

    __slots__ = ("client_help", "columns", "empty", "footer", "load", "name", "out_help", "summary")

    def __init__(
        self,
        name: str,
        load: Callable[..., Sequence[Mapping[str, Any]]],
        columns: Sequence[str],
        empty: str,
        summary: str,
        out_help: str,
        *,
        footer: Callable[[Sequence[Mapping[str, Any]]], str] | None = None,
        client_help: str | None = None,
    ) -> None:
        self.name = name
        self.load = load
        self.columns = columns
        self.empty = empty
        self.summary = summary
        self.out_help = out_help
        self.footer = footer
        self.client_help = client_help


def window_report(spec: ReportSpec, *, with_client: bool = True) -> click.Command:
    """Build a ``report X --from --to [--client] [--out]`` command from its spec."""

    def command(
        ctx: click.Context,
        database: Database,
        since: str,
        until: str,
        client_code: str | None = None,
        target: Path | None = None,
    ) -> None:
        rows = spec.load(database, since=since, until=until, client_code=client_code)
        report_table(ctx, rows, spec.columns, target=target, empty=spec.empty, footer=spec.footer)

    command.__doc__ = spec.summary
    built: Callable[..., Any] = command_scope(write=False)(command)
    built = out_option(spec.out_help)(built)
    if with_client:
        built = click.option(
            "--client", "client_code", default=None, help=spec.client_help or "Only this client."
        )(built)
    built = click.option(
        "--to", "until", required=True, help="Last day of the window, YYYY-MM-DD."
    )(built)
    built = click.option(
        "--from", "since", required=True, help="First day of the window, YYYY-MM-DD."
    )(built)
    return click.command(spec.name)(built)


def moment_report(
    spec: ReportSpec, *, days: int | None = None, window_key: str = "days", help_text: str = ""
) -> click.Command:
    """Build a ``report X --at DAY [--days N] [--client] [--out]`` command from its spec.

    ``days`` adds a trailing window measured back from the day, for the reports that divide a
    balance by the billing behind it; the loader is handed it as ``days`` and the option is absent
    from the command when the spec does not ask for it.
    """

    def command(
        ctx: click.Context,
        database: Database,
        moment: str,
        client_code: str | None = None,
        target: Path | None = None,
        window_days: int = 90,
    ) -> None:
        options: dict[str, Any] = {"at": moment, "client_code": client_code}
        if days is not None:
            options[window_key] = window_days
        rows = spec.load(database, **options)
        report_table(ctx, rows, spec.columns, target=target, empty=spec.empty, footer=spec.footer)

    command.__doc__ = spec.summary
    built: Callable[..., Any] = command_scope(write=False)(command)
    built = out_option(spec.out_help)(built)
    built = click.option(
        "--client", "client_code", default=None, help=spec.client_help or "Only this client."
    )(built)
    built = click.option("--at", "moment", required=True, help="The day to report at, YYYY-MM-DD.")(
        built
    )
    if days is not None:
        built = click.option(
            "--days",
            "window_days",
            default=days,
            show_default=True,
            help=help_text or "Days of history to read back from the day.",
        )(built)
    return click.command(spec.name)(built)


def _adapted(load: Callable[..., Sequence[Mapping[str, Any]]], mapping: dict[str, str]) -> Loader:
    """Pass a report's options to a loader under the names that loader expects.

    The report factory hands every loader the same options; a loader whose arguments are named
    differently - or which takes fewer of them - is adapted here by naming, once, rather than by
    writing the same three-line closure again for each shape.
    """

    def adapted(database: Database, **options: Any) -> Sequence[Mapping[str, Any]]:
        return load(database, **{target: options[source] for source, target in mapping.items()})

    return adapted


def without_client(load: Callable[..., Sequence[Mapping[str, Any]]]) -> Loader:
    """Adapt a window loader that has no client argument to the report factory."""
    return _adapted(load, {"since": "since", "until": "until"})


def without_client_at(load: Callable[..., Sequence[Mapping[str, Any]]]) -> Loader:
    """The one-day version of :func:`without_client`."""
    return _adapted(load, {"at": "at"})


def with_client_as(load: Callable[..., Sequence[Mapping[str, Any]]], keyword: str) -> Loader:
    """Adapt a loader whose client argument is named something else, such as ``actor``."""
    return _adapted(load, {"since": "since", "until": "until", "client_code": keyword})
