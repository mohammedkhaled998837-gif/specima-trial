# Security and data handling

## Data the tool holds

| Table | What it holds | Sensitivity |
| --- | --- | --- |
| `clients`, `sites` | Organisation names and billing contacts | Commercial |
| `samples`, `custody_events` | Sample codes, collection times, temperatures, who handed what to whom | Operational |
| `results`, `qc_results` | Analytical values and control results | Commercially sensitive |
| `invoices`, `payments` | Amounts and settlement | Financial |
| `audit_entries` | Who changed what, and when | Investigative |

No personal data beyond a billing contact and an operator name is required.
Sample codes are laboratory identifiers; a laboratory that needs to keep site
addresses out of the tool can put them in its own records and use the site code.

## Where data goes

Nowhere, unless an operator turns error reporting on. The CLI reads and writes one
local SQLite file and makes no request of its own. The single exception is
`SPECIMA_SENTRY_DSN`: when it is set, an unexpected exception's traceback, the
package version, the environment name and the command are sent to that project,
with fields named like a secret dropped first. Unset - the default - nothing is
constructed and nothing leaves the machine. `docs/data-and-egress.md` states the
same in one page for a reviewer.

## Operating it safely

* Keep the database on a filesystem only the laboratory's account can read; the
  file is created `0600` and the directory should match.
* Back up with `specima db backup --to PATH`, which uses SQLite's backup API and
  is safe while the database is in use, rather than by copying a file that is
  being written.
* Set `SPECIMA_ACTOR` per workstation so the audit trail names the bench rather
  than "cli".
* Treat the audit trail as evidence: do not edit it, and do not delete entries.
