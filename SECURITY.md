# Security

## What the tool protects

* **Money and results are exact.** Amounts are integer cents and analytical
  values are `Decimal`; nothing is stored as a float.
* **Every change is audited.** Each mutation writes an `audit_entries` row with
  the actor, the action, the entity and the record before and after it. The
  trail is append-only.
* **The database file is private.** It is created with mode `0600`.
* **SQL is parameterised.** Values are always bound; identifiers come from a
  closed set in code, never from user input.
* **Secrets are not in the tree.** `.env` files are ignored, `.env.example`
  carries no values, and CI runs `pip-audit` against the lockfile.

## What the tool does not do

**The actor is attribution, not authentication.** Specima records the name it is
given (`--actor` or `SPECIMA_ACTOR`). It does not verify that the person at the
keyboard is that person, and a single-writer SQLite database on a shared depot
machine cannot. If you need separation of duties between the analyst who enters
a result and the reviewer who releases it, the operating system account and the
file permissions are what enforce it; the audit trail records what happened for
a later investigation.

There is no network surface: the CLI reads and writes one local database file.
No sample data, client data or results leave the machine.

## Reporting a problem

Open a private security advisory on the repository. Do not open a public issue
for anything that could expose a laboratory's data.

## Advisories in development tools

The dependency audit covers the packages that install with specima: `click`,
`sentry-sdk`, `structlog` and `typing-extensions`. That is the list in
`[project] dependencies`, and `scripts/audit_runtime.py` (which runs `pip-audit`)
is what CI runs, so a finding there fails the push.

A development tool is outside that audit on purpose. It never reaches a user of the
package, and a fix for it can sit behind a Python version this package still
supports. When one of those has an open advisory, it is recorded here by name, CVE
and reason, and the audit keeps its scope:

| Package | Advisory | Why it stays |
| --- | --- | --- |
| `filelock` | CVE-2026-144388 | comes in through the development toolchain, not the runtime set; no fixed release supports Python 3.10, which this package supports |

Nothing on this list is installed with specima. If a package moves between the two
lists, this table and the audit move with it.
