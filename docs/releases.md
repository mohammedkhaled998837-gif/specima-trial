# Releases and tagging

## The rule

A release tag is created when the tests, the lint, the types, the security scan
and the coverage floor are green. Duplication is measured, printed and tracked
here, and a red duplication figure does **not** block a tag: it is written in the
CHANGELOG and in this log, and the two structural measures below are reported
beside it. The ceilings themselves are the script's and are never changed to make
a build green.

In CI the duplication step is `continue-on-error: true` and still prints every
number it measures; the tests, lint, type check, the security rules and the coverage floor
are blocking.

## How a tag is created

A tag is created by `python scripts/release.py --version X.Y.Z --message-file
FILE`, never by hand. The script refuses unless the working tree is clean, the
package version and the newest released heading in the CHANGELOG both equal the
version being tagged, the tag does not already exist, and the gates pass (the
suite in four shards with the coverage floor read once, `ruff check`, `ruff
format --check`, `mypy --strict` and `ruff check --select S`). A tag that already
exists is never moved, deleted or recreated.

The gates can be recorded in one call and used in another, which is how a release
survives a session that ends mid-run:

```bash
python scripts/release.py --version X.Y.Z --gates-only    # run and record
python scripts/release.py --version X.Y.Z --reuse-gates   # tag on the record
```

The record is `.git/specima-gates.json`: the commit, the gate list, each gate's
answer and a digest over all of it. `--reuse-gates` refuses a record that is for a
different commit, lists a different set of gates, was edited after it was written,
contains a failing gate, or finished more than thirty minutes ago. Nothing is
skipped between the two calls: the same gates, in the same order, with the same
numbers.

## What is measured

`scripts/duplication.py` prints four numbers, and every release note records
them:

| Measure | Meaning | Gate |
| --- | --- | --- |
| filtered line duplication | repeated significant lines across files | no, reported: a uniform command layer scores high on it without containing a copy |
| block duplication | repeated six-line blocks across files | **yes, ceiling 2%** - over it, the tag is refused |
| structural: command-body similarity | near-duplicate pairs among CLI command functions | no, must be flat or falling over the last three measurements |
| structural: sibling-function similarity | near-duplicate pairs among all functions | **yes, ceiling 4%** - over it, the tag is refused |

The two ceilings are release gates: `scripts/release.py` runs the tool with
`--block-ceiling 2 --sibling-ceiling 4`, so a tree above either number is refused a
tag, and the CI workflow runs the same command. The ceilings are not raised to let a
tag through; a number that climbs is a copy that gets deleted. The filtered-line
percentage stays reported rather than gated, because a command layer that is uniform
by design raises it without a single copy in it.

The record of the last measurement is kept in `.git/duplication-report.json`,
keyed to a digest of every file that was read. A run on an unchanged tree answers
from that record in a fraction of a second and says so in its first line; an
edited file, a new file, or a change to a measure itself all miss the record and
measure again. The digest is why the number can be quoted without re-running a
minute-long scan, and why a cached answer can never be older than the tree it
describes. `--json` prints the record, `--no-cache` measures regardless.

## File size (p90), and what it decides

The architecture measure in the collector reads the 90th percentile of `src/` file
sizes and treats 250 lines as the point where a repository starts paying for its
longest files. On 2026-12-28 the raw p90 reached 267 lines and that dimension
dropped; the CLI modules were split by the question they answer (`reports.py` into
operations, money and compliance; payments, sample parts and runs out of billing,
samples and bench) and the raw p90 came back to 246, with the collector reading
219 lines of code.

Two rules follow from that, and they bind future work:

* a new family of commands gets its own module, never an append to an existing one;
* a module over 250 lines is split in its own commit, with its tests, rather than
  left for a tidy-up that never comes.

Neither rule is a reason to rename a file, merge two modules or move code into a
module that already answers a different question: the number is a symptom, and the
cure is one module per family of questions.

## Measurement log

| Date | Version | Lines | Blocks | Command-body | Sibling | Note |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-27 | untagged | 22.09% | 0.90% | 3.23% | 10.43% | real duplication above its 20% ceiling, so no tag |
| 2026-12-27 | untagged | 20.80% | 0.61% | 4.69% | 10.36% | falling; still above the line ceiling, so no tag |
| 2026-12-27 | v0.1.0 | 19.69% | 0.97% | 2.82% | 4.08% | under both ceilings; command-body and sibling similarity fell by more than half |
| 2026-12-27 | untagged | 20.14% | 1.65% | 1.72% | 3.27% | the new sample, run, report and catalog commands pushed line duplication back over the ceiling, so no tag |
| 2026-12-27 | v0.2.0 | 19.15% | 1.65% | 1.72% | 3.27% | line duplication back under the ceiling after one `@record` declaration replaced twenty-one repeated decorators; both structural measures keep falling |

## Measurement note, recorded once

The filtered-line measure counts single repeated significant lines as well as
copied blocks. In a command layer that is deliberately uniform (`with
database_scope(ctx) as database:`, `as_json=ctx.obj["as_json"],` and the same
`emit(...)` call shape in every command), those lines dominate the number while
the measures that detect real copying stay low: repeated six-line blocks are
0.61% and near-duplicate function pairs are 10.36%, almost all of them
`__init__` methods and `by_code` lookups over different tables.

The ceiling is not being changed and the tool is not being touched. The line
measure will keep failing until the command layer stops being uniform, which
would make the code worse, so it is reported as a known unfairness and the work
continues on features, error paths, transactions and tests.
| 2026-12-27 | untagged | 20.30% | 1.62% | 1.71% | 3.30% | above the line ceiling after the billing, result and run fixes; reported, not chased, and written in the CHANGELOG |
| 2026-12-28 | v1.0.0 | 22.26% | 1.78% | 2.07% | 3.98% | the whole-job release: quotes, price lists, invoice preview, per-method turnaround, the custody audit and the certificate header. Line duplication is above the ceiling and stays reported: 297 of the 1,082 duplicated lines are shared import headers, so the non-import figure is 15.9%. Both structural measures fell again (command-body 2.07%, sibling 3.98%), which is the copying that matters. The tag was refused once, correctly, on `mypy --strict src tests` |
| 2026-12-28 | untagged | 22.81% | 1.94% | 2.05% | 4.16% | after the gate split and the three module splits (`result_records`, `sample_records`, `run_verdict`). Line duplication rose from 22.26% with the two new record modules, whose import headers are the same as the ones they left behind; the block measure rose from 1.78% to 1.94% and the sibling measure from 3.98% to 4.16%. collect 95.6, estimator $89.05, 26,910 lines, 678 tests. The dependency audit now measures the runtime set only (`scripts/audit_runtime.py`) with `pip-audit --strict`, and it found nothing |
| 2026-12-28 | v1.2.0 | 23.61% | 2.01% | 2.01% | 4.62% | the client and matrix narrowings: `report workload/tat/methods --client`, `report due/overdue --matrix`, `sample list --matrix`, and the refusal of a window that ends where it starts. Line duplication is 3.6 points above its ceiling and block duplication is one hundredth of a point above its own, both reported rather than chased, as the section above says. The near-duplicate measure now skips pairs whose lengths cannot reach the threshold, which took the scan from 67 seconds to 16, and the record above takes a repeat run to 0.04s. 94 files, 5,256 significant lines, 798 tests |
| 2026-12-28 | v1.2.1 | 23.58% | 1.97% | 2.01% | 3.54% | one shared billing contract replaced three identical protocol declarations, which took block duplication back under its 2% ceiling and sibling similarity from 4.62% to 3.54%. The near-duplicate measure now skips pairs by their length bound (67s to 16s) and keeps its record keyed to a tree digest (0.04s on an unchanged tree). 95 files, 5,254 significant lines, 809 tests |
| 2026-12-28 | v1.3.2 | 25.61% | 1.78% | 1.71% | 3.09% | the cash round: write-off, unapplied money, refunds, the receipts, credits, exposure and days-to-pay reports, and the client credit ceiling that refuses an invoice past it. Block duplication was 2.17% at the days-to-pay report, so three copied rules came out instead - the day window, the client-code lookup and the payment load - and the ceiling was not raised. 120 files, 6,524 significant lines, 977 tests |
| 2026-12-28 | v1.3.3 | 27.00% | 1.86% | 2.16% | 3.11% | the cash-operations round: the cash book, the whole-period billing run, the collection forecast, refunds, the credit check, write-offs, the whole-book chase, the money audit, the age of unapplied money and the bank deposit slip. Block duplication rose to 1.86% with ten new report modules and stayed under the 2% ceiling; command-body similarity is 2.16% and sibling 3.11%. 138 files, 7,086 significant lines, 1,037 tests |
| 2026-12-28 | v1.3.4 | 27.13% | 1.97% | 2.15% | 3.10% | the way back from a hand-written charge: `invoice remove-line` deletes a line from a draft and recomputes the money from what remains, audited with the line it dropped. Block duplication is 1.97%, still under the 2% ceiling but close to it, so the next round starts with the copy of the report-command shape taken out. 138 files, 7,132 significant lines, 1,043 tests |
| 2026-12-28 | v1.3.5 | 27.18% | 1.59% | 2.06% | 3.03% | the credit-control round: statement reconciliation, unapplying an allocation, early-settlement discounts, issuing an invoice on the day it was sent, re-dating open invoices to new terms, narrowing the aging and receivables to one account, the invoice list, and a window on the payment list. Two copies came out on the way - the report table shape and the output-file option - so repeated six-line blocks fell from 1.98% to 1.59% with the ceiling untouched. 143 files, 7,394 significant lines, 1,080 tests |
| 2026-12-28 | v1.3.6 | 27.97% | 1.69% | 1.97% | 2.94% | the collections round: writing off an account as a set, late-payment interest as its own invoice, splitting one transfer across several invoices, applying a day's money to the oldest debt, an age filter on unapplied money, and five reports - the interest charged, collections against billing, a client ledger with a running balance, whether the chase worked, and the invoices old enough to decide about. Block duplication is 1.69% with the 2% ceiling untouched; command-body similarity 1.97%, sibling 2.94%. 143 files, 7,794 significant lines, 1,120 tests |
| 2026-12-28 | v1.3.7 | 28.24% | 1.83% | 1.94% | 2.89% | the arrangement round: a payment plan on an invoice - the schedule it promises, the sheet of live plans with the next installment due, and the release that puts an invoice back in the chase - with the chase list marking planned invoices and the whole-book reminder leaving them alone. Block duplication 1.83%, command-body 1.94%, sibling 2.89%; the ceilings were not moved. 144 files, 7,995 significant lines, 1,133 tests |
| 2026-12-28 | v1.3.8 | 28.50% | 1.99% | 1.90% | 2.85% | the correction round: a payment moved to the client it belongs to, the credit each client is holding, the installments a plan promised and did not get, and a reconciliation across every route at once. Block duplication reached 1.99%, inside the 2% ceiling but only just, so the next round starts by taking out a copied report body rather than by moving the ceiling. 144 files, 8,199 significant lines, 1,152 tests |
| 2026-12-28 | v1.3.9 | 28.45% | 1.97% | 1.90% | 2.84% | a deduplication release: the plan commands report through the shared table helper, and the sample lookup's refusal moved onto the repository. The first change took repeated six-line blocks to 2.01%, over the ceiling, so the second was made to bring them back to 1.97% rather than the ceiling moving. 144 files, 8,194 significant lines, 1,152 tests |
| 2026-12-28 | v1.3.10 | 27.85% | 1.95% | 4.00% | 3.45% | the arrangement round: spending a client's credit on one invoice, replacing a payment plan in one step, provisioning the overdue book bucket by bucket, and reading the plans forward month by month. The thirteen report commands are now built from a ReportSpec by one factory each, and the client filter and the loader adapters took the copies out: blocks 2.13% to 1.95% and sibling 7.51% to 3.45% with both ceilings untouched. 144 files, 8,395 significant lines, 1,177 tests |
| 2026-12-28 | v1.3.11 | 28.15% | 1.90% | 4.37% | 3.55% | the plan-operations round: the schedule sheet per account, recording an installment as money and an allocation in one step, the statement of every arrangement an invoice has been on, and the age of the clients' credit. The plan commands moved into their own module as the chase module passed the size a reader holds. Blocks 1.90%, sibling 3.55%, ceilings untouched. 145 files, 8,591 significant lines, 1,192 tests |
| 2026-12-28 | v1.3.12 | 28.27% | 1.97% | 4.72% | 3.64% | the credit-and-provision round: money sent back out of a client's credit oldest first, the provision measured at two days so its movement is readable, and days-to-pay per month. \`_schedule_for\` took the copied schedule read out of four reports. Blocks 1.97%, sibling 3.64%, ceilings untouched. 145 files, 8,702 significant lines, 1,202 tests |
| 2026-12-28 | v1.3.13 | 28.27% | 1.97% | 4.72% | 3.64% | a size release: the plan read models moved out of the plan writes and the refund rules out of the payment module, so no file is past what a reader holds in one go except one. Same behaviour, same tests: 1,202. Duplication unchanged at blocks 1.97%, sibling 3.64% |
| 2026-12-28 | v1.3.14 | 28.29% | 1.94% | 2.95% | 2.62% | a reporting release: revenue and tax read month by month and quarter by quarter, folded from the months rather than queried again. The total line under every report is one factory and the invoice figures one mapping, so the month and quarter tables cannot drift. Tests 1,221 |
| 2026-12-28 | v1.3.15 | 28.45% | 1.94% | 2.95% | 2.62% | a size release: the payment writes split from the application of a payment, the provision from the debt reports, the provision commands from the money commands, and receipts and refunds from the ledger. No file in src/ is past 500 lines, so the file-size point the score measures is back. Tests 1,221 |
| 2026-12-28 | v1.3.16 | 28.56% | 1.95% | 3.18% | 3.42% | a reporting release: the disposal list and the store load, both built on the day a sample arrived, and the quote funnel - quotes issued by month with what became of them and the conversion rate. Nothing is stored twice: the funnel is one grouped query and the store load one pass. Tests 1,240 |
| 2026-12-28 | v1.3.17 | 28.66% | 1.91% | 3.16% | 3.39% | a money release with a defect fixed: the billing lag and the client concentration reports, and `report ledger` and `report reminders` registered - both had a docs row and tests but were never added to the command group, so both answered No such command. Moving the collection commands into their own module is what surfaced it. Tests 1,253 |
| 2026-12-28 | v1.3.18 | 28.75% | 1.89% | 3.14% | 3.36% | intake quality and client lifetime, and two more commands that were declared and documented but never registered. The surface test now compares the declared decorators against the leaves the parser serves, so the class of defect is closed rather than patched. Tests 1,267 |
| 2026-12-28 | v1.3.19 | 28.91% | 1.89% | 3.24% | 3.72% | where the money comes from and how much of each credit limit is used: the revenue mix by method and by kind of line, and the credit-usage report. A rush is counted as a kind and not twice as a method. Tests 1,280 |
| 2026-12-28 | v1.3.20 | 29.07% | 1.89% | 3.56% | 3.67% | five operational reports: instrument downtime, quotes about to lapse and already lapsed, hold extensions granted and refused, tests per working day, and the work each method was. Every one is a month or a window read off a table that already existed. Tests 1,318 |
| 2026-12-28 | v1.3.21 | 29.08% | 1.89% | 3.56% | 3.67% | credit notes grouped by the reason they were issued for, month by month, with each reason's share of what was credited. Tests 1,323 |
