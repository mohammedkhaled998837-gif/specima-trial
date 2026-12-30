# Specima

Specima is the operations system for an environmental testing laboratory: the
bench that receives water, soil and waste samples from client sites, runs the
analytical methods, holds results behind quality control until the run is
proven, compares what came back against the permit limits that apply to the
site, and bills the client for the work.

It is built for a contract laboratory with a handful of instruments and a few
hundred samples a week, and it is opinionated about the things a spreadsheet
gets wrong:

* a result is not a number until it is qualified: below the detection limit is
  `<0.5`, not `0`;
* a run is not released until its quality control passes the Westgard rules;
* a sample that arrived warm, unsealed or past its hold time is rejected, and
  the rejection is recorded with the reason;
* a permit exceedance is computed against the limit that applied on the
  collection date, in the unit of the limit;
* every change is audited with the analyst who made it.

## Contents

- [Install](#install)
- [Quick start](#quick-start)
- [What it does](#what-it-does)
- [Exit codes](#exit-codes)
- [Error tracking](#error-tracking)
- [Monitoring](#monitoring)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Where things live](#where-things-live)
- [Development](#development)
- [Licence](#licence)

## Install

```bash
uv sync --locked          # runtime dependencies from uv.lock
uv pip install --no-deps -e .
```

Without installing, the package runs as a module, and the exit status is the
same as the console script's:

```bash
python -m specima --db ./lab.db db init
```

Or run it in a container:

```bash
docker build -t specima .
docker run --rm -v specima-data:/data specima db init
docker run --rm -v specima-data:/data specima db status
```

## Quick start

```bash
# 1. Create the database and apply the schema.
specima db init --db ./lab.db

# 2. Register the client whose samples will arrive.
specima --db ./lab.db --actor nour client add \
  --code NW-1 --name "Northline Water" --tax-bp 500 --terms 30

# 3. Register a sample the client collected, then record what the counter saw.
specima --db ./lab.db --actor nour sample register \
  --client NW-1 --code NW-0001 --matrix groundwater \
  --collected-at 2026-03-14T07:00:00Z

specima --db ./lab.db --actor nour sample receive NW-0001 \
  --received-at 2026-03-14T09:15:00Z --temperature 4.5 \
  --volume-ml 500 --hold-hours 48

# 4. Read the trail.
specima --db ./lab.db sample show NW-0001
specima --db ./lab.db --json sample list
```

## What it does

| Area | What the tool enforces |
| --- | --- |
| Intake | Seals, receipt temperature, volume and hold time counted from collection. A sample is accepted or rejected with recorded reasons, never silently. |
| Chain of custody | Every hand-over is a row with the actor, the counterparty and the instant. |
| Quality control | Westgard `1-3s`, `2-2s`, `R-4s`, `4-1s`, `10x`; a failure blocks release of the run. |
| Results | Qualified values (`<`, estimated, rejected), dilution multiplied back, comparison against permit limits in the limit's unit. |
| Money | Integer cents, negotiated price lists by date, rush surcharges, invoices, payments and credit notes. |
| Audit | Every mutation recorded with the actor and the record before and after. |

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The question was answered |
| 1 | Negative answer, or a partial answer reported as partial |
| 2 | Unusable input or environment |

Errors carry stable codes (`HB-1000` and up) in text and, with `--json`, in a
structured object:

```json
{"error": {"code": "HB-1001", "message": "no such sample", "context": {"code": "NW-9"}}}
```

## Error tracking

An unexpected failure is written to a local JSON-lines log before anything else
happens, so a laboratory with no network still keeps the record:

```
$SPECIMA_ERROR_LOG                    # default: ~/.local/state/specima/errors.jsonl
{"ts": "2026-12-27T18:20:00+00:00", "command": "specima result import",
 "kind": "RuntimeError", "message": "...", "traceback": "..."}
```

Set `SPECIMA_SENTRY_DSN` and the same failure is also sent to Sentry, tagged with
the command and the version. The DSN is read at runtime from the environment, so
the image is the same either way; without it nothing leaves the machine. Events
are sent with `send_default_pii` off and credentials (`password`, `token`,
`api_key`, cookies, request bodies) redacted on the way out.

```sh
export SPECIMA_SENTRY_DSN='https://<key>@<host>/<project>'
export SPECIMA_ENV=production          # the Sentry environment tag
```

Only unexpected exceptions are reported. A domain error, such as a missing
sample or a refused result, is an answer and keeps its documented exit status.

## Monitoring

`specima metrics` prints the work counters in the Prometheus text format:
samples registered, instruments registered, results released, invoices issued.
The counters are bumped inside the transaction that does the work, so a scraper
reads the work the database committed, not a second opinion about it.

```sh
specima metrics                                  # to stdout, for a scraper
specima metrics --output /var/lib/node_exporter/textfile/specima.prom
```

The file form is written atomically for a textfile collector. The counters are
also readable directly in the `counters` table.

## Configuration

Everything the CLI reads from the environment, with what happens when it is not
set. The defaults are what a single bench wants; the container sets the first
three from its compose file.

| Variable | Default | What it changes |
| --- | --- | --- |
| `SPECIMA_DB` | `specima.db` | The SQLite file. `--db` overrides it. |
| `SPECIMA_ACTOR` | `cli` | The name written on every change the command makes. |
| `SPECIMA_LOG_LEVEL` | `warning` | `info` and up go to stderr as structured records; `--verbose` sets it to `info`. |
| `SPECIMA_SENTRY_DSN` | unset | Where unexpected failures are reported. Unset means nowhere: the local error log is still written. |
| `SPECIMA_ENV` | `production` | The environment tag sent with a failure. |
| `SPECIMA_ERROR_LOG` | `~/.local/state/specima/errors.jsonl` | The local record of unexpected failures. |

A run of the CLI never writes to the database without a transaction, so a
failure leaves the database as it was. The one thing that is not transactional is
the local error log: a failure that cannot be recorded is worse than useless.

## Troubleshooting

| What you see | What it means | What to do |
| --- | --- | --- |
| `HB-1000: database is not initialised` | The file exists but has no schema. | `specima db init` |
| `HB-1001: no such sample` | The code is not in this database, or it belongs to another client. | `specima sample list --client CODE` |
| Exit `1` with a message, not a traceback | A domain rule said no. The message names the rule and the numbers behind it. | Read it: it is the answer, not a failure. |
| Exit `2` | The input or the environment cannot be used. | Fix the input; `specima doctor` checks the environment. |

The runbook in `docs/runbook.md` covers the operational cases: a rejected sample,
an instrument out of calibration, a run whose controls failed, and restoring a
backup.

## Where things live

* `src/specima/domain/` — the rules: measured values, quality control, intake,
  pricing, state machines. No storage, no wall clock.
* `src/specima/store/` — SQLite: connection, migrations, repositories, audit.
* `src/specima/cli/` — parse, call, format.
* `docs/architecture.md` — the shape and why.
* `docs/command-reference.md` — every command, flag and exit status.
* `docs/runbook.md` — what to do when a run fails, a sample is rejected, a
  backup is needed.
* `docs/security.md` — data held, where it goes, what the actor means.

## Development

```bash
uv sync --locked --all-extras
uv run pytest -q
ruff check src tests && ruff format --check src tests
mypy --strict src tests
python scripts/duplication.py src --ceiling 20 --block-ceiling 2
```

CI runs the same checks on Python 3.10, 3.11 and 3.12 across Linux, macOS and
Windows, plus a wheel build and a smoke test of the installed console script.
See `CONTRIBUTING.md`.

## Licence

MIT. See `LICENSE`.
