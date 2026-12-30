# Data and egress

## Stored locally

Everything. Specima has one store: the SQLite file given by `--db` or
`SPECIMA_DB`. It holds clients, sites, samples, custody events, ordered tests,
runs, control results, results, invoices, payments and the audit trail.

## Sent over the network

Nothing by default. The package makes no request of its own: no licence check, no
update check, no usage counter.

The one exception is error tracking, and it is off until an operator turns it on.
`telemetry.py` starts Sentry only when `SPECIMA_SENTRY_DSN` names a project; with
no DSN nothing is constructed and nothing is sent, which is the supported way to
run in a laboratory with no network. When it is on, what leaves the machine is
the traceback of an unexpected exception, the package version, the environment
name from `SPECIMA_ENV`, and the command that was running. The tags pass through
`SECRET_KEYS`, so a field named like a password, token, key, cookie, secret or DSN
is dropped before the event is built. Every exception is also written to the local
JSON-lines log first, so an installation with no collector still keeps its
failures.

## Logged

The CLI writes to stdout (the answer) and stderr (the error). There is no log
file and no log directory. If an operator redirects output to a file, that file
is theirs to protect.

## Backups

`specima db backup --to PATH` takes a consistent copy with SQLite's backup API,
which is safe while the database is in use. Where that copy goes, how often it is
taken and how long it is kept are the operator's decisions: the tool never
uploads, schedules or rotates a backup, and it never deletes one.
