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
- [Billing and corrections](#billing-and-corrections)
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

## Quick start: one sample, from the counter to the bill

The steps run as they stand, in one shell. `new_id` keeps the identifier a command
prints, so a later step can name that record.

```bash
export SPECIMA_DB=./lab.db SPECIMA_ACTOR=nour
new_id() { awk '$1 == "id" { print $2 }'; }
DAY=$(date -u +%F)
MONTH=${DAY%-*}

# 1. The database, the client and what the laboratory measures. Once.
specima db init
specima client add --code NW-1 --name "Northline Water" --tax-bp 500 --terms 30
specima catalog analyte-add --code AS --name Arsenic --unit mg/L
METHOD=$(specima catalog method-add --code ICP --name "Metals by ICP" --technique ICP-MS | new_id)
ARSENIC=$(specima catalog method-analyte-add --method ICP --analyte AS --unit mg/L \
  --detection-limit 0.001 --reporting-limit 0.005 --hold-hours 4320 --price-cents 2500 | new_id)
CONTROL=$(specima catalog material-add --code LCS --lot L1 --level normal \
  --method ICP --expiry 2099-12-31 | new_id)
specima catalog limits-set --material LCS --method-analyte $ARSENIC \
  --mean 0.1 --sd 0.005 --from $DAY

# 2. The counter: register the sample, record what arrived, order the test.
specima sample register --client NW-1 --code NW-0001 --matrix groundwater \
  --collected-at ${DAY}T00:00:00Z
specima sample receive NW-0001 --received-at ${DAY}T00:00:00Z \
  --temperature 4.5 --volume-ml 500 --hold-hours 48
TEST=$(specima test order NW-0001 --method-analyte $ARSENIC | new_id)

# 3. The bench: a run needs a control reading before it can be completed.
RUN=$(specima run create --method $METHOD --analyst nour | new_id)
specima run attach $RUN --test-id $TEST --position 1
specima run start $RUN
specima run control $RUN --material $CONTROL --method-analyte $ARSENIC --value 0.101
RESULT=$(specima result enter $TEST --value 0.012 | new_id)
specima run complete $RUN

# 4. A second person verifies and releases. The analyst is refused.
specima --actor mona result verify $RESULT
specima --actor mona result release $RESULT
specima sample certificate NW-0001

# 5. The bill and the money. Work is billed in the month it was released.
specima invoice bill-all --period $MONTH-01..$DAY --issue-date $DAY
specima invoice list
specima payment record --client NW-1 --amount 26.25 --method bank_transfer \
  --received-on $DAY --reference TR-1
specima payment allocate TR-1 --invoice INV-${DAY%%-*}-00001 --amount 26.25
specima report statement --client NW-1 --from $MONTH-01 --to $DAY
```

Without `SPECIMA_DB` and `SPECIMA_ACTOR`, give `--db` and `--actor` before the
command: `specima --db ./lab.db --actor nour client list`.

## What it does

| Area | What the tool enforces |
| --- | --- |
| Intake | Seals, receipt temperature, volume and hold time counted from collection. A sample is accepted or rejected with recorded reasons, never silently. |
| Chain of custody | Every hand-over is a row with the actor, the counterparty and the instant. |
| Quality control | Westgard `1-3s`, `2-2s`, `R-4s`, `4-1s`, `10x`; a failure blocks release of the run. |
| Results | Qualified values (`<`, estimated, rejected), dilution multiplied back, comparison against permit limits in the limit's unit. |
| Money | Integer cents, negotiated price lists by date, rush surcharges, invoices, payments and credit notes. |
| Audit | Every mutation recorded with the actor and the record before and after. |

## Billing and corrections

Use your own account, dates and document numbers. Back up an existing
database before applying pending migrations with `specima db init`.

### Bill a month

```bash
specima invoice bill-all --period 2026-03-01..2026-03-31 --issue-date 2026-03-31 --dry-run
specima invoice bill-all --period 2026-03-01..2026-03-31 --issue-date 2026-03-31
specima report statement --client NW-1 --from 2026-03-01 --to 2026-03-31
specima report movements --client NW-1 --from 2026-03-01 --to 2026-03-31
```

The run includes released work on held and closed accounts. Read each
note for account status and drafts held by a credit limit. Use
`--draft-only` for review before issue. A draft reserves the work.
Only issued invoices enter the books. A quote billed in advance covers
its orders when released.

Orders keep the price and rush terms selected for the collection date.
Older orders without a saved rush rate use a collection-date lookup.
A quote carries its agreed prices and tax. A regular draft takes the
account tax rate when built. Later rate changes leave issued amounts intact.

### Correct a sent or paid bill

Read the original positions and earlier corrections first. You can use
invoice numbers and payment references in place of long IDs.

```bash
specima invoice lines INV-2026-00001
specima invoice show INV-2026-00001
specima invoice correct INV-2026-00001 --line 2 --quantity 9 --reason "count checked"
specima invoice correct INV-2026-00001 --line 2 --description "Sample storage" --reason "wording"
specima invoice credits INV-2026-00001
specima invoice payments INV-2026-00001
```

Enter the **new total quantity** each time. Going from 10 to 9 credits one
unit. Entering 11 next bills two more. Corrections post today at the
original price and tax rate. Wording alone moves no money. The original
due date stays in place. An increase issues a separate bill. A reduction
frees excess cash on its original receipt. Check `specima payment receipt REF`
before allocating or refunding that balance.

For a separate charge, choose `--taxable` or `--exempt`. For a credit
against an open line, give the **net** amount. At 5% a 40.00 line returns
42.00. Without `--line` the amount includes tax. These examples are independent.

```bash
specima invoice add-line INV-2026-00001 --description Courier --amount 40 --taxable
specima invoice credit INV-2026-00001 --line 2 --amount 40 --issued-on 2026-04-01 --reason "duplicate"
```

### Replace a whole invoice

Use this route to cancel a released-work bill entirely. Credit notes prevent
voiding. Repeat the unapply command for every live allocation listed by
the void refusal. If a receipt appears twice, use the `--allocation` value
in the message. Use the actual replacement date, on or after the void.
Substitute the new draft number returned by the build.

```bash
specima payment unapply REF --invoice INV-2026-00001 --reason "replace bill"
specima invoice void INV-2026-00001 --reason "replace bill"
specima invoice build --client NW-1 --period 2026-03-01..2026-03-31 --issue-date 2026-04-04
specima invoice add-line INV-2026-00002 --description Storage --quantity 1 --amount 40
specima invoice issue INV-2026-00002 --on 2026-04-04
specima payment allocate REF --invoice INV-2026-00002 --amount 26.25
specima db check-books
```

For identical lines use `specima invoice reissue INV-2026-00001 --on 2026-04-04`
in place of building, editing and issuing.

Date ranges include both named days. Timestamp ranges stop just before
the end. In `report movements`, charge changes the bill, applied changes
the amount covered and cash changes the client's cash balance. Unapplying
leaves cash in the account. A refund reduces it. Compare `report ledger`
with the statement and `report vat` with the tax split. Future money is
refused. A genuine late entry appears on its business date. For an old
void or reversal without enough audit evidence, the command warns that
dated totals exclude the affected document.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The question was answered |
| 1 | Negative answer, or a partial answer reported as partial |
| 2 | Unusable input or environment |

Errors carry stable codes (`SP-1000` and up) in text and, with `--json`, in a
structured object:

```json
{"error": {"code": "SP-1001", "message": "no such sample", "context": {"code": "NW-9"}}}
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
| `SP-1000: database is not initialised` | The file exists but has no schema. | `specima db init` |
| `SP-1001: no such sample` | The code is not in this database, or it belongs to another client. | `specima sample list --client CODE` |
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
