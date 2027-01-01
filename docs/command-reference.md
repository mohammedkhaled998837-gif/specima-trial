# Command reference

Every command accepts the group options below before the command name.

| Option | Default | Meaning |
| --- | --- | --- |
| `--db PATH` | `specima.db` | The SQLite database. Also `SPECIMA_DB`. |
| `--actor NAME` | `cli` | The name recorded on every change. Also `SPECIMA_ACTOR`. |
| `--json` | off | Emit JSON instead of text. Accepted on the group or on any command. |

## `specima doctor`

Checks that the installation can do its job: the database directory is
writable, the database file exists, the schema is at the current version, and
the integrity check passes. This is what the container's `HEALTHCHECK` runs and
what `docs/runbook.md` asks an operator to run first.

Exit: `0` when every check passes; `1` when one fails (the JSON carries the
individual checks); `2` when the database cannot be opened.

`scripts/healthcheck.sh` wraps this command for supervisors: it runs `specima
doctor --json` under a timeout (20 seconds by default, `--timeout` to change it)
and maps the result to `0` healthy, `1` unhealthy or timed out, `2` the probe
itself could not run. The image's `HEALTHCHECK` and the compose service both run
that script, so an operator and the container ask the same question.

## `specima report receivables`

What each client owed on a given day, biggest debt first: the number of open
invoices, the oldest due date among them, and the total still owed.

The figure is the sum of that client's invoice balances as of the day - the same
balance rule `invoice show` prints for one invoice and `report aging` buckets by
lateness. Paid means allocated by that day, not received: cash that arrived and
was not applied is the client's credit, and `report statement` shows it as
received.

Exit: `0` when the report is produced, `2` when the date is unusable.

## `specima report statement`

What one client was invoiced, credited and paid between two days, and what the
account comes to:

```
$ specima report statement --client NW-1 --from 2026-03-01 --to 2026-04-30
line     amount_cents
opening  0
invoiced 262500
credited 62500
paid     100000
unapplied 0
closing  100000
```

The arithmetic is document-dated: `closing = opening + invoiced - credited -
paid`, where each term counts the documents dated on or before the day. A voided
invoice is not on the statement, a credit note reduces what is owed without
pretending cash arrived, and a payment counts on the day it was received.

Cash received and not yet applied to an invoice is the one place the statement and
the invoice balances legitimately differ: an invoice only knows about allocations,
while a client who has handed over the money expects it to show. `unapplied` is
that money, and the sum of the per-invoice balances (`invoice show`) equals the
closing figure plus it - 2,625 = 1,625 + 1,000 when 10.00 arrived and nobody
applied it. A test asserts the relation.

`--out PATH` writes the same six lines as a delimited file, which is what the office
sends to the client; `--json` emits the figures with the client and the window.

Exit: `0` when the statement is produced; `2` when the client is unknown or the
window runs backwards.

## `specima metrics`

Prints the work counters in the Prometheus text exposition format (version
0.0.4): samples registered, instruments registered, results released, invoices
issued, plus a `specima_build_info` gauge carrying the running version. Every
counter carries its `# HELP` and `# TYPE` line.

The counters are bumped inside the transaction that does the work, so the number
a scraper reads is the work the database committed; an action that rolls back
leaves no counter behind. A counter that has never moved is absent rather than
zero.

`--output PATH` writes the document to a file instead, atomically, for a
textfile collector (`node_exporter --collector.textfile.directory=...`): the
collector never sees half a document. A scraper can equally run the command and
read stdout.

Exit: `0` when the document was written; `2` when the database is not
initialised.

### `db check-books`

`db verify` answers the file's question - the schema is current and SQLite reads every page - and says
nothing about the arithmetic. This runs six checks over the books and names the rows that break each
one: an invoice's total against its net and tax, its net against its lines, its paid figure against the
allocations applied to it, the allocations and credits against the total, each payment against what was
applied from it, and each released result against the state of its test.

The table states how many rows each check found and the first three identifiers, so a finding can be
opened straight away. `--json` returns the same answer with the checks inside one object.

Exit: `0` when every check passed; `1` when a check found something.

## `specima db`

### `db init`

Creates the database file (mode `0600`), applies every pending migration and
reports which files ran. Running it twice is a no-op. After an upgrade of Specima,
every other command outside `db` refuses the older file until this has run.

Exit: `0` applied or nothing to do; `2` the directory is missing or a migration
does not apply.

### `db backup --to PATH`

Takes a consistent copy of the database with SQLite's backup API and writes it
`0600`. Refuses to overwrite an existing file.

Exit: `0`; `2` when the target exists, its directory is missing, or the copy
fails.

### `db restore --from PATH [--force]`

Replaces the database with a verified backup. The file must be a SQLite database whose
integrity check passes and whose schema this build knows; a database that already holds
clients is refused unless `--force` is given, and `--force` copies the database being
replaced to `<database>.before-restore` first. The backup file itself is never written to.

Exit: `0`; `2` for a missing file, a file that is not a database, a backup from a newer
schema, or a database with data and no `--force`.

### `db verify`

Runs `PRAGMA integrity_check` and reports its verdict.

Exit: `0` when the verdict is `ok`; `2` when the database cannot be read.

### `db status`

Reports the schema version, the migrations this database has not applied yet, and row
counts for clients, samples, ordered tests, results and invoices. A database behind the
release says so here, before a command fails on the missing table.

Exit: `0`; `2` when the database has not been initialised (the message names
`specima db init`).

## `specima client`

### `client add --code CODE --name NAME [--email EMAIL] [--phone PHONE] [--tax-bp N] [--terms DAYS]`

Creates a client. The code is upper-cased and must be 2 to 16 characters of
letters, digits or dashes. The tax rate is basis points (500 = 5.00%); payment
terms are days (0 to 365).

Exit: `0` created; `2` duplicate code (`SP-1002`) or invalid field (`SP-1000`).

### `client status CODE --set active|on_hold|closed`

Moves an account between the three states. The status is enforced, not decorative:
`on_hold` is a credit stop, so no new work can be ordered for the client, while
`closed` also refuses a new quote or invoice. Work already under way is still
invoiced - that is why an account is put on hold rather than deleted.

Exit: `0` changed (or already in that state); `2` unknown code or status.

### `client list [--status active|on_hold|closed]`

Lists clients ordered by code. Exit: `0`.

### `client show CODE`

Shows one client by code. Exit: `0`; `2` unknown code (`SP-1001`).

## `specima catalog`

| Command | What it does |
| --- | --- |
| `catalog analyte-add --code --name --unit` | Add an analyte. |
| `catalog method-add --code --name --technique [--instrument ID]` | Add a method. |
| `catalog method-analyte-add --method CODE --analyte CODE --unit --detection-limit --reporting-limit --hold-hours --price-cents` | Put an analyte on a method with its limits, hold time and price. |
| `catalog analytes` | Every analyte the laboratory can measure. |
| `catalog methods` | Every method with the instrument it runs on. |
| `catalog material-add --code --lot --level low\|normal\|high --method CODE --expiry DATE` | Add a control material. |
| `catalog limits-set --material CODE --method-analyte ID --mean --sd --from DATE` | Set control limits for a material and analyte. |
| `catalog show` | Count what the catalog holds. |

Exit: `0`; `2` for a duplicate code (`SP-1002`), an unknown unit, a reporting
limit below the detection limit, or a non-positive SD (`SP-1000`).

## `specima site`

| Command | What it does |
| --- | --- |
| `site add --client CODE --code CODE --name NAME --matrix MATRIX` | Register a monitoring site. |
| `site limit --site ID --analyte CODE --comparison max\|min\|range --unit U --from DATE [--lower V] [--upper V]` | Record the permit limit in force from a date. |
| `site compliance SAMPLE_CODE` | Judge every released result on the sample against the limit that applied on its collection date. |

`site compliance` exits `0` when nothing fails, `1` when at least one result is
an exceedance or a shortfall, and `2` when the sample or its site cannot be
used. A non-detect is only evidence about a ceiling: against a floor it is
reported `indeterminate`, never guessed.

## `specima test`, `specima run`, `specima result`

| Command | What it does |
| --- | --- |
| `test order SAMPLE_CODE --method-analyte ID [--rush] [--aliquot LABEL]` | Order an analyte on a sample. The method's hold time sets the due date. Rush uses the client's rate in basis points (5000 is 50%). |
| `test list [SAMPLE_CODE] [--status STATE] [--due-before DAY]` | List ordered tests, narrowed by sample, state and day; `--due-before` includes work due during that day, so a bench can ask what it owes by Friday. |
| `test show TEST_ID` | Show an ordered test, and why it was cancelled or sent back. |
| `run create --method ID --analyst NAME [--instrument ID]` | Create a planned run. |
| `run attach RUN_ID --test-id ID --position N [--dilution N]` | Attach an ordered test to a planned run. |
| `run start RUN_ID` | Start a run that has at least one test. |
| `run control RUN_ID --material ID --method-analyte ID --value V` | Record a control result; prints the Westgard verdict and the rule. |
| `test cancel TEST_ID --reason TEXT` | Cancel an ordered test that will not be run; a test that already has a result is refused. |
| `test requeue TEST_ID --reason TEXT` | Put a running test back on the worklist when the run it was on stopped; it leaves that run and keeps its due date, and its sample goes back to `in_testing` if it had finished. |
| `run abort RUN_ID --reason TEXT` | Abandon a run; it and its controls stay in the record and its tests leave the worklist. |
| `run list [--status STATE]` | Runs, newest first, with the analyst and the instrument. |
| `test extend-request TEST_ID --hours N --reason TEXT` | Ask for more time on an ordered test; one open request at a time. |
| `test extend-decide EXTENSION_ID --approve/--refuse [--note TEXT]` | Decide a request; only a grant moves the test's due date. |
| `test extensions TEST_ID` | The extension requests on one test, oldest first. |
| `run complete RUN_ID` | Complete the run; refused with `SP-1100` when a control failed. |
| `result enter TEST_ID --value V [--qualifier Q] [--comment TEXT]` | Enter a value (draft). |
| `result verify RESULT_ID` | Verify a draft or an amended result. |
| `result release RESULT_ID` | Release a verified result whose run is complete. |
| `result amend RESULT_ID --value V [--qualifier Q] [--comment TEXT]` | Amend a released result; the old and new values stay in the audit trail. |
| `result import FILE` | Enter results from a delimited file: `sample`, `analyte`, `value`, and optionally `qualifier` and `comment`. One savepoint per row; a refused row is reported with its line number and the command exits `1` when any row was refused. |
| `result pending [--stage STAGE]` | Results not yet released, with the run's state and what is holding each one up. |
| `result export --sample CODE [--to PATH]` | Write one sample's results as a delimited file with the columns the import accepts, plus status and release date. |
| `result history RESULT_ID` | Every recorded change to one result: entry, verification, release, amendment. |

### `test show TEST_ID`

A cancelled test keeps its row: the sample is here, the work will not happen, and the reason was
written to the audit entry when it was cancelled. `test show` prints the row with the sample it
belongs to, the dates, the price and whether it was rush, and adds the reason for a cancelled test
or for one that is back on the worklist after a requeue.

Exit: `0`; `1` when no test carries that identifier.

## `specima price`

A negotiated price is what one client pays for one test inside a window. Ordering
a test resolves it: the price in force on the day the sample was collected wins,
and the catalog price answers when the client has no agreement covering that day.
The price and rush rate in force on the collection date are saved when the test is ordered.
`price set` warns when another list already prices the same test on one of its days, and names the
command that ends the earlier list. Until then ordering that test is refused.
Use `price set --rush-bp` with 0 to 10000 whole basis points. For example, 5000 is 50%.
On a 25.00 test that adds 12.50 before tax. `price copy` preserves the rush rate even
when the base price changes. With no rate, `test order --rush` still places the order
and prints a warning. JSON carries the same message in `warning`.

| Command | What it does |
| --- | --- |
| `price set --client CODE --name NAME --from DATE [--to DATE] --method M --analyte A --amount A [--rush-bp N]` | Put one negotiated price in force. Rush is in basis points (5000 is 50%). Setting the same client, list and start date again updates that list instead of creating a second one. |
| `price copy --from-client CODE --to-client CODE --name NAME --from DAY [--to DAY] [--uplift-bp BP]` | Copy one client's agreed prices onto another account, with an optional uplift in basis points. |
| `price list --client CODE` | Every negotiated price this client has, with the window it applies in and its rush surcharge. |

## `specima quote`

A quote is a priced offer: it promises a price for a window, it does not charge
anything. Each line is priced by the rule the invoice uses - the client's price
list as it stood on the issue date, and the catalog price when no list covers the
test - and the client's tax rate is applied once to the net.

| Command | What it does |
| --- | --- |
| `quote create --client CODE --issue-date DATE --valid-until DATE --item METHOD/ANALYTE[:QTY]` | Price a basket of tests and record it as a draft quote. Repeat `--item` for more lines; the quantity defaults to 1. |
| `quote show QUOTE_ID` | The quote's head, every line with its agreed, ordered and remaining quantities and unit price, and the total. |
| `quote list [--client CODE]` | Quotes, newest first, with their status and total. |
| `quote order QUOTE_ID --sample SAMPLE_CODE` | Order one of each remaining test on a new sample at the quoted prices. The quote must be accepted and the sample must belong to the same client; each ordered test records the quote it came from. |
| `quote send QUOTE_ID` | Mark a draft as sent; the offer now stands until `valid_until`. |
| `quote accept QUOTE_ID` | Record the client's acceptance. |
| `quote decline QUOTE_ID [--reason TEXT]` | Record a refusal, with the reason kept in the audit trail. |
| `quote expire --as-of DATE` | Close every sent quote whose window ended before that day, and print the ones it closed. |

A quote moves `draft` -> `sent` -> `accepted` / `declined` / `expired`, and each
move is refused from any other state. `accepted` quotes are never expired: the
sweep only closes what is still open. Orders still have to fall within the offer window.

Use the quote number or ID. Each `quote order` takes one of every test still available
on a different sample for that client. With two arsenic tests and one lead test, the first
sample gets both and the second gets arsenic alone. Repeated lines for the same test
are used in line order. Cancelling a test keeps its place used. `quote show` lists
`ordered` and `remaining` per line. An advance invoice covers all those orders.
Otherwise, released tests are billed once using the quote's prices and tax rate.
Bill quotes with different rates separately using `quote invoice` before period billing.

### `client timeline CODE [--out PATH]`

An account's file is spread across the quote book, the sample register and the invoice book, and the
question when an account goes quiet is always the same: when did they last send a sample, what did we
quote them, what do they still owe, and when did they last pay. This reads those tables into one
list, oldest first: the opening, every quote with its status and value, every sample collected, every
invoice, every credit and every payment that arrived.

A reversed payment is left out because it is not money that came in. The opening is pinned to the top,
because backfilled data can carry a creation date later than the first quote, and a file that starts
with a quote from an account that did not exist yet reads as a mistake.

Exit: `0`; `2` for an unknown account code.

### `quote explain NUMBER`

A quote is a priced offer: it carries the lines, the price list each line was answered from, the
client's tax rate and a validity window. `quote show` prints the offer as it stands; this puts the
arithmetic and the outcome in one place - the header with the validity window, each line with its
method, analyte, quantity and where its price came from, and the invoices linked to the
quote or its orders. Advance bills and reissues are included. For older records without
links, the same client's unlinked tests on the quoted method and analyte are possible matches.

A quote with no invoice against it yet is the ordinary case and reads as `no invoice yet`. `--json`
returns the same figures with both lists inside one object.

Exit: `0`; `2` for an unknown quote number.

### `invoice explain NUMBER`

An invoice is read from four tables: the header carries net, tax and total, the lines carry what was
charged, the credit notes carry what was taken back, and the allocations carry what the payments
settled. `invoice lines`, `invoice credits` and `invoice payments` each show one of them, and the
question a client asks on the phone needs all of them at once. This prints the four in order - the
header, the charges in position order, each credit with its reason, each payment with its reference
and method - and ends with the balance left after both.

The balance never goes below zero: an invoice that was over-credited still owes nothing. `--json`
returns the same figures as one object, with the three lists inside it.

Exit: `0`; `2` for an unknown invoice number.

## `specima invoice`, `specima payment`

| Command | What it does |
| --- | --- |
| `invoice preview --client CODE --period START..END --issue-date DATE` | What the invoice for the period would say - client, period, due date, net, tax, total and each line - without writing anything. The build reads the same draft, so the preview and the invoice cannot disagree. |
| `invoice build --client CODE --period START..END --issue-date DATE` | Draft an invoice from the tests released in the period. |
| `invoice issue INVOICE_ID` | Issue a draft invoice; the due date comes from the client's terms. |
| `invoice issue INVOICE_ID --on DAY` | Issue a draft on the day it was actually sent; the due date moves with it, and a future day is refused. |
| `invoice credit INVOICE_ID --amount A --reason TEXT --issued-on DATE` | Credit part of an open invoice. |
| `invoice correct INVOICE_ID --line N [--quantity N] [--description TEXT] --reason TEXT` | Correct the quantity or wording of a sent or paid line, dated today at its original price and tax. |
| `invoice reissue INVOICE_ID --on DAY` | Raise a replacement for a voided invoice: the same lines, a new number, priced from the lines. |
| `invoice show INVOICE_ID` | Show an invoice with its balance, and why it was voided when it was. |
| `invoice list [--client CODE] [--status S] [--due-before DAY] [--out PATH]` | Every invoice, newest first, with what each still owes. |
| `invoice void INVOICE_ID --reason TEXT` | Void an invoice that has taken no money; a paid invoice is credited instead. |
| `invoice write-off INVOICE_ID --reason TEXT --issued-on DAY` | Clear what an invoice still owes by crediting the whole of it; the credit note carries a number and the reason. |
| `invoice bill-all --period START..END --issue-date DATE [--draft-only] [--dry-run] [--out PATH]` | Bill every account with released work for one period in a single pass, skipping the ones with nothing released. |
| `invoice remind-all --on DAY --channel C [--client CODE] [--min-days N] [--note TEXT] [--out PATH]` | Record one reminder for every invoice overdue enough to chase, skipping the ones already asked about today. |
| `invoice plan INVOICE_ID --agreed-on DAY --first-on DAY --count N [--every-days N] [--note TEXT]` | Put an invoice on a payment schedule and print the dates it promises. |
| `invoice plans --at DAY [--client CODE] [--out PATH]` | Every live plan, with the installment due next and what is still owed. |
| `invoice plan-release INVOICE_ID --on DAY --reason TEXT` | End a plan, so the invoice is chased again. |
| `invoice plan-record INVOICE_ID --installment N --on DAY --method METHOD [--reference TEXT]` | Record one installment of a plan: the payment and the allocation, in one step. |
| `invoice plan-change INVOICE_ID --agreed-on DAY --first-on DAY --count N [--every-days N] --reason TEXT [--note TEXT]` | Replace the plan on an invoice: the old one ends as the new one starts. |
| `invoice write-off-all --client CODE --reason TEXT --issued-on DAY [--dry-run]` | Write off every open invoice of one account, one credit note each, or show what would be cleared. |
| `invoice add-line INVOICE_ID --description TEXT --amount A` | Add a charge - storage, disposal, a courier - to a draft invoice; the net, tax and total are recomputed from the lines. |
| `invoice remove-line INVOICE_ID --position N` | Take a line off a draft invoice and recompute what it charges from the lines that remain. |
| `invoice discount INVOICE_ID --percent P --reason TEXT --issued-on DAY` | Credit a percentage of what an invoice still owes, as a numbered credit note. |
| `invoice late-fee INVOICE_ID --as-of DAY --rate-bp N` | Charge simple interest on an overdue invoice, as its own numbered invoice. |
| `invoice lines INVOICE_ID` | What one invoice charged for, in the order it prints; the amounts add up to its net. |
| `invoice payments INVOICE_ID` | The payments applied to one invoice, oldest first; their amounts add up to its `paid_cents`. |
| `invoice credits INVOICE_ID` | The credit notes issued against one invoice, with the net and tax each reverses; their amounts add up to the invoice's `credited_cents`. |
| `invoice export [--client CODE] [--since DATE] [--to PATH]` | Export invoices as a delimited file with the amounts in cents, including what is still owed. |
| `payment list [--client CODE]` | Payments received, with the amount allocated and the amount still unapplied. |
| `payment list [--client CODE] [--from DAY] [--to DAY] [--out PATH]` | The same list narrowed to a window of days, and written to a file when asked. |
| `payment record --client CODE --amount A --method M --received-on DATE --reference REF` | Record money received. A `--received-on` after the database's clock is refused: money cannot arrive tomorrow, and a date that has not happened would count in the receivables and the revenue of a period that has not started. |
| `payment allocate PAYMENT_ID --invoice ID --amount A` | Apply part of a payment; refused when it exceeds the invoice balance or the payment. |
| `payment unapplied [--client CODE]` | Money that arrived and no invoice has claimed yet, oldest first, with the total still unapplied. |
| `payment transfer PAYMENT_ID --to-client CODE --reason TEXT` | Move a payment to the client it actually belongs to, keeping its reference and date. |
| `payment unapplied [--client CODE] [--min-days N] [--out PATH]` | The same list narrowed to money held at least N days, and written to a file when asked. |
| `payment transfer PAYMENT_ID --to-client CODE --reason TEXT` | Move a payment to the client it actually belongs to, keeping its reference and date. |
| `report unapplied-age --at DAY [--client CODE] [--out PATH]` | Unapplied money with how many days each payment has been waiting, oldest first. |
| `report unapplied-by-client --at DAY [--client CODE] [--min-days N] [--out PATH]` | Unapplied money added up per account, largest first. |
| `report unbilled-by-method --at DAY [--client CODE] [--out PATH]` | Finished work no invoice has claimed, grouped by the method that produced it. |
| `report unbilled-trend --at DAY [--days N] [--client CODE] [--out PATH]` | The unbilled pile at each month end, with the change on the month before. |
| `report unbilled-age --at DAY [--client CODE] [--out PATH]` | The unbilled money banded by how long it has waited, oldest band last. |
| `report unbilled --at DAY [--client CODE] [--detail] [--out PATH]` | Released work that no invoice has claimed, and what it is worth. |
| `report deposit-slip --on DAY --method M [--out PATH]` | One day's receipts by one route, as the slip that goes to the bank. |
| `payment apply-oldest PAYMENT_ID` | Apply a payment to the client's oldest open invoices, in due-date order, until it runs out. |
| `payment receipt PAYMENT_ID` | One payment as a receipt: who paid, how, what it settled and what no invoice has claimed yet. |
| `payment allocations PAYMENT_ID` | Where one payment went: the invoices it paid and how much of each; the amounts add up to the payment's allocated total. |
| `payment reverse PAYMENT_ID --reason R` | Take back a payment that never reached an invoice; refused once any of it has been allocated. |
| `payment refund PAYMENT_ID --amount A --method M --refunded-on DAY --reason TEXT` | Send part of a payment back to the client, out of what is still unapplied. |
| `payment refunds PAYMENT_ID` | Every refund paid out of one payment, oldest first, with the day, the route and the reason. |
| `payment reconcile --on DAY --method M --total A [--tolerate A] [--out PATH]` | Compare a statement line against the day's recorded receipts for one route, and close it or not. |
| `payment credit-refund --client CODE --amount AMOUNT --method METHOD --on DAY --reason TEXT` | Send money back out of a client's unapplied credit, oldest money first. |
| `payment reconcile-all --on DAY [--line METHOD:AMOUNT ...] [--tolerate AMOUNT] [--out PATH]` | Reconcile one day across every route, comparing only the lines that were given. |
| `payment unapply PAYMENT_ID --invoice ID --reason TEXT` | Take an allocation off an invoice, putting the money back in the payment. |
| `payment split PAYMENT_ID --line INVOICE_ID:AMOUNT ...` | Apply one payment across several invoices in one step, all of it or none of it. |
| `payment apply-all --on DAY [--client CODE]` | Apply the money that arrived on one day to each client's oldest open invoices. |
| `payment apply-credit --client CODE --invoice INVOICE_ID [--amount AMOUNT]` | Spend a client's unapplied money on one invoice, oldest money first. |

## `specima instrument`

| Command | What it does |
| --- | --- |
| `instrument add --code CODE --name NAME [--serial SERIAL]` | Register an instrument. |
| `instrument calibrate --code CODE --on DATE --due DATE` | Record a calibration certificate and the day it lapses. |
| `instrument show CODE` | The instrument, its status and its calibration dates. |
| `instrument list [--status active|maintenance|retired]` | Every instrument with its calibration dates. |
| `instrument maintenance --code CODE --reason TEXT [--note TEXT] [--started-on DAY] [--cost AMOUNT] [--vendor TEXT]` | Take an instrument out of service and record the window: the day it started, what the work costs and who did it. No run can be planned on it until it returns. |
| `instrument windows --code CODE` | The maintenance windows recorded for one instrument, with the days, the reason, the cost and the vendor. |
| `instrument service --code CODE [--ended-on DAY]` | Put a maintained instrument back into service and close its maintenance window. |
| `instrument due --on DAY [--within N]` | Instruments whose calibration has lapsed or lapses within N days (30 by default), lapsed first, with the days left. |
| `instrument history CODE` | Every recorded change to the instrument: registration, calibration, maintenance, return to service. |

A run cannot be created on an instrument that is retired, has no calibration on
record, or whose calibration fell due before the run was planned: the command
exits `1` with the instrument code and the date that lapsed (`SP-1100`).

## `specima report`

| Command | What it does |
| --- | --- |
| `report tat --from INSTANT --to INSTANT [--target-hours N] [--client CODE]` | Turnaround for released results, with the share inside the target and releases per day; `--client` narrows both to one client. |
| `report due --at INSTANT [--within-hours N] [--client CODE] [--matrix MATRIX] [--out PATH]` | The horizon's work, soonest first, with each sample's matrix; `--client` and `--matrix` narrow it and `--out` writes the shift handover (`sample,matrix,status,due_at,hours_left,rush`).
| `report due-weekday --from DAY --to DAY [--out PATH]` | Which day of the week the bench's promises fall on, Sunday first. |
| `report custody --from INSTANT --to INSTANT` | Samples collected in the window whose chain of custody does not hold up: no custody entry, no receipt recorded, or work released without a receipt. |
| `report method-volume --from DAY --to DAY [--out PATH]` | Tests ordered per method, month by month, at their list price. |
| `report methods --from INSTANT --to INSTANT [--target-hours N] [--client CODE]` | Turnaround per method and analyte in the window, worst percentage first, with the released count, mean and worst minutes and the share inside the target. |
| `report receipt-lag --from DAY --to DAY [--out PATH]` | Days from collection to receipt, per client, month by month. |
| `report receipts --from DAY --to DAY [--out PATH]` | Money received in a window, grouped by method, with the count and the total for each. |
| `report receipts-pace --from DAY --to DAY [--out PATH]` | Each month's collections against the same month a year earlier. |
| `report receipts-month --from DAY --to DAY [--out PATH]` | Money received month by month, and how it arrived. |
| `report receipt-weekday --from DAY --to DAY [--out PATH]` | Which day of the week the money arrives, Sunday first. |
| `report card-share-pace --from DAY --to DAY [--out PATH]` | The card share of the money each month, against the same month a year earlier. |
| `report refund-share --from DAY --to DAY [--client CODE] [--out PATH]` | What share of the money received from each account went back out, month by month. |
| `report refunds --from DAY --to DAY [--client CODE] [--out PATH]` | Money that left the account in a window, with the payment each refund came out of and why. |
| `report writeoff-reasons --from DAY --to DAY [--client CODE] [--out PATH]` | Why debts were given up on, month by month, and what each reason cost. |
| `report writeoff-pace --from DAY --to DAY [--client CODE] [--out PATH]` | Each month's write-offs against the same month a year earlier. |
| `report writeoff-share --from DAY --to DAY [--client CODE] [--out PATH]` | What share of each account's billing the office gave up on. |
| `report writeoffs --from DAY --to DAY [--client CODE] [--out PATH]` | Invoices written off in a window, with what each one cleared and why. |
| `report late-fees --from DAY --to DAY [--client CODE] [--out PATH]` | Interest charged on overdue invoices in a window, with the invoice each fee was charged for. |
| `report late-fee-candidates --at DAY [--client CODE] [--out PATH]` | Late unpaid invoices that no late fee has been charged on. |
| `report writeoff-candidates --at DAY [--min-days N] [--client CODE] [--out PATH]` | The invoices overdue long enough that the office should decide about them, biggest first. |
| `report application-lag --from DAY --to DAY [--client CODE] [--out PATH]` | How long money sits before anyone applies it to an invoice, per account. |
| `report audit-money --from DAY --to DAY [--actor NAME] [--out PATH]` | Every money change recorded in a window, oldest first, with who made it and the amount the entry carries. |
| `report exposure --at DAY [--out PATH]` | What each client still owes, net of the money received and not yet applied, worst exposure first. |
| `report dso --from DAY --to DAY [--client CODE] [--out PATH]` | How long each client took to pay the invoices a window settled, with the worst invoice named. |
| `report dso-pace --from DAY --to DAY [--client CODE] [--out PATH]` | Whether each account is paying faster than it did a year earlier. |
| `report dso-over-terms --from DAY --to DAY [--client CODE] [--out PATH]` | How far past its own terms each account paid, worst first. |
| `report dso-month --from DAY --to DAY [--client CODE] [--out PATH]` | How long clients took to pay, month by month. |
| `report credits --from DAY --to DAY [--client CODE] [--out PATH]` | Credit notes issued in a window, with the invoice and the reason each reversed. |
| `report client-balance --at DAY [--client CODE] [--out PATH]` | Where every account stands on one day: billed, credited, received, owed, unapplied. |
| `report client-credit --at DAY [--out PATH]` | Money each client is holding with us: received, and no invoice has claimed it. |
| `report container-mix --from DAY --to DAY [--out PATH]` | What the samples arrived in, month by month. |
| `report credit-cover --at DAY [--days N] [--client CODE] [--out PATH]` | How many days of their own billing each client's credit would cover. |
| `report credit-age --at DAY [--client CODE] [--out PATH]` | How long each client's unapplied money has been sitting with us. |
| `report credit-headroom --at DAY [--breached] [--out PATH]` | How much room each account has left under its credit ceiling. |
| `report credit-share --from DAY --to DAY [--client CODE] [--out PATH]` | What share of each account's quarter came back as a credit note. |
| `report credit-method --from DAY --to DAY [--out PATH]` | Which methods the money came back from, the most credited first. |
| `report credit-usage --at DAY [--out PATH]` | Each client's credit limit against what it owes on a day. |
| `report credit-pace --from DAY --to DAY [--out PATH]` | Each month's credit notes against the same month a year earlier. |
| `report credit-note-age --from DAY --to DAY [--client CODE] [--out PATH]` | How long after the invoice each account's corrections arrived. |
| `report credit-reasons --from DAY --to DAY [--out PATH]` | Credit notes grouped by the reason they were issued for, month by month. |
| `report cashflow --from DAY --to DAY [--out PATH]` | Invoiced, credited and received per month, with what the month did to the bank balance. |
| `report cashbook --from DAY --to DAY [--out PATH]` | The days that moved money, with the receipts, the refunds and a running figure across the window. |
| `report collections --from DAY --to DAY [--client CODE] [--out PATH]` | Of what was billed each month, how much has been paid, with the share in basis points. |
| `report ledger --client CODE --from DAY --to DAY [--out PATH]` | One document per row with the balance running behind it, for a client's accountant. |
| `report movements --from DAY --to DAY [--client CODE] [--out PATH]` | Every dated charge, credit, allocation, receipt and refund, one row each. |
| `report forecast --at DAY [--within N] [--out PATH]` | What the open invoices should bring in, week by week, with the overdue money first. |
| `report maintenance --from DAY --to DAY [--out PATH]` | What each instrument cost to keep working in a window: windows, days out of service and the total in cents. |
| `report chase --at DAY [--client CODE] [--out PATH]` | Overdue invoices, oldest debt first, with what is still owed, when each was last chased and how many times. |
| `report chase-effect --from DAY --to DAY [--client CODE] [--out PATH]` | Which accounts pay after a reminder, and which never do. |
| `report reminders --from DAY --to DAY [--client CODE] [--out PATH]` | Every reminder recorded in a window, and whether the invoice was paid after it. |
| `report zero-rated --from DAY --to DAY [--client CODE] [--out PATH]` | What each account was billed with no tax on it, largest exposure first. |
| `report vat --from DAY --to DAY [--out PATH]` | Taxable base and tax per rate for a period, with the credits that reversed them, both days included. |
| `report tax-by-client --from DAY --to DAY [--client CODE] [--out PATH]` | The tax charged to each account, quarter by quarter, and the rate it came out at. |
| `report tax-month --from DAY --to DAY [--out PATH]` | The tax a return is filed for, month by month. |
| `report tax-quarter --from DAY --to DAY [--out PATH]` | The tax a return is filed for, quarter by quarter. |
| `report volume --from INSTANT --to INSTANT [--client CODE] [--out PATH]` | Samples collected, tests ordered and results released, per month. |
| `report workload [--client CODE]` | How many tests sit in each stage, for the whole laboratory or one client. |
| `report qc-loss --from DAY --to DAY [--out PATH]` | What the runs that failed their controls were worth, method by method. |
| `report qc-chart --from DAY --to DAY [--material CODE] [--analyte CODE] [--out PATH]` | Every control point in a window, with how far it sat from its mean. |
| `report hold-clash --at DAY [--client CODE] [--out PATH]` | Tests whose hold time ends before the day they are due, the widest gap first. |
| `report outage-clash --at DAY [--client CODE] [--out PATH]` | Tests due while their instrument is off the bench, the worst squeeze first. |
| `report qc-expired --from DAY --to DAY [--out PATH]` | Control results run on a material past its expiry date, the oldest first. |
| `report dilution-limit --from DAY --to DAY [--out PATH]` | Released results whose dilution pushed the reporting limit past the permit limit. |
| `report instrument-idle --from DAY --to DAY [--out PATH]` | Days each instrument stood idle in a window, the most idle first. |
| `report instrument-dependency --at DAY [--days N] [--out PATH]` | What each instrument carries, and the work promised on it inside the horizon. |
| `report qc-material-life --from DAY --to DAY [--out PATH]` | How far each control lot went, and how much shelf life it has left. |
| `report qc-warn-streak --from DAY --to DAY [--out PATH]` | How many runs in a row each method's controls warned. |
| `report verification-lag --from DAY --to DAY [--out PATH]` | Who entered the results, and how many are still waiting to be checked. |
| `report stale-drafts --at DAY [--days N] [--client CODE] [--out PATH]` | Draft invoices and open quotes older than the age, the oldest first. |
| `report custody-gaps --from DAY --to DAY [--client CODE] [--out PATH]` | Samples with no receipt on their chain of custody, the released ones first. |
| `report courier-lag --from DAY --to DAY [--horizon-days N] [--out PATH]` | Which hand-over brings the samples in late, and by how much. |
| `report permit-limits --at DAY [--site CODE] [--out PATH]` | The permit limits in force on a day, and how much work was judged under each. |
| `report run-verdicts --from DAY --to DAY [--out PATH]` | How the controls came out, method by method, the worst first. |
| `report price-drift --from DAY --to DAY [--out PATH]` | What one test on each method was billed at, quarter by quarter. |
| `report analyst-mix --from DAY --to DAY [--out PATH]` | What each person did in a window, split by hand-overs, entries, checks and runs. |
| `report analyte-mix --from DAY --to DAY [--out PATH]` | Which analytes the bench measures, and what each one earned. |
| `report chain-dwell --from DAY --to DAY [--out PATH]` | How many days each client's samples spent on the bench and at the desk. |
| `report qualifier-mix --from DAY --to DAY [--out PATH]` | How much of each method's output was a non-detect, an estimate or a rejection. |
| `report matrix-mix --from DAY --to DAY [--out PATH]` | What kind of work came in: the tests each matrix carried and what they were billed at. |
| `report method-readiness [--out PATH]` | What each method is missing: an instrument, a control for its analytes, or a price. |
| `report method-drift --from DAY --to DAY [--out PATH]` | Which methods took a bigger share of the bench than in the period before. |
| `report hold-usage --from DAY --to DAY [--out PATH]` | How much of each method's hold window the work used, the closest to the limit first. |
| `report client-turnaround-drift --from DAY --to DAY [--out PATH]` | Whether each client's work is coming back faster or slower than the period before. |
| `report intake-weekday --from DAY --to DAY [--out PATH]` | Which day of the week brings the samples in, the busiest first. |
| `report intake-condition --from DAY --to DAY [--out PATH]` | How many samples arrived with no temperature recorded or a broken seal. |
| `report run-size --from DAY --to DAY [--out PATH]` | How many tests each run carries, and how many runs carry only one. |
| `report unguarded-runs --from DAY --to DAY [--out PATH]` | The completed runs that carried no control, method by method. |
| `report qc --from INSTANT --to INSTANT` | Per control material: controls recorded, passed, warned, failed, and the last rule that fired. |
| `report rework-methods --from DAY --to DAY [--out PATH]` | Which method's tests went back on the worklist, worst first. |
| `report rush-pace --from DAY --to DAY [--client CODE] [--out PATH]` | The rush premium month by month against the same month a year earlier. |
| `report rush-revenue --from DAY --to DAY [--client CODE] [--out PATH]` | What the rush surcharge was worth, per account and month. |
| `report rush-share --from DAY --to DAY [--out PATH]` | How much of each client's work is rush, by count and by value. |
| `report rush-method --from DAY --to DAY [--out PATH]` | What the rush premium is worth, method by method. |
| `report requeue-reasons --from DAY --to DAY [--out PATH]` | Why tests went back on the worklist, month by month. |
| `report rejections --from DAY --to DAY [--client CODE] [--out PATH]` | What arrived each month, what was turned away, and the reason that accounts for most. |
| `report rejection-pace --from DAY --to DAY [--client CODE] [--out PATH]` | What the rejections cost each month against the same month a year earlier. |
| `report rejection-value --from DAY --to DAY [--client CODE] [--out PATH]` | What the samples that were turned away were worth, per account and month. |
| `report rejection-reasons --from DAY --to DAY [--client CODE] [--out PATH]` | Every reason a sample was turned away, month by month. |
| `report revenue --from INSTANT --to INSTANT [--out PATH]` | Per client: invoices issued in the window, net, tax, total, paid and outstanding, in cents. |
| `report revenue-month --from DAY --to DAY [--out PATH]` | Invoiced, credited and still owed, month by month. |
| `report revenue-quarter --from DAY --to DAY [--out PATH]` | The same figures folded into quarters. |
| `report revenue-kind --from INSTANT --to INSTANT [--out PATH]` | Totals by stored line kind, including rush premiums within test lines. |
| `report bench-value --from INSTANT --to INSTANT [--out PATH]` | What an hour of each method's bench time earns. |
| `report revenue-method --from INSTANT --to INSTANT [--top N] [--out PATH]` | What each method was billed in a window, largest first, with its share of the whole. |
| `report hold-trend --at DAY [--days N] [--client CODE] [--out PATH]` | What the hold queue was worth in each of the last months. |
| `report hold-value --from DAY --to DAY [--client CODE] [--out PATH]` | What the hold queue is worth, per client. |
| `report hold-extensions --from DAY --to DAY [--out PATH]` | Hold extensions asked for month by month, with what was granted. |
| `report extension-reasons --from DAY --to DAY [--out PATH]` | Why the bench asked for more hold time, month by month. |
| `report instruments --from INSTANT --to INSTANT [--out PATH]` | Runs, tests and controls carried by each instrument, beside its calibration date. |
| `report invoice-fate --from DAY --to DAY [--out PATH]` | What became of the invoices raised each month: paid, part paid, open, voided, written off. |
| `report invoice-size --from DAY --to DAY [--out PATH]` | How the invoice book is shaped: counts and value per size band, month by month. |
| `report instrument-revenue --from DAY --to DAY [--client CODE] [--out PATH]` | What each instrument earned, year by year, and the price of one test on it. |
| `report instrument-payback --from DAY --to DAY [--out PATH]` | What each instrument earned against what it cost to keep working. |
| `report instrument-cost --from DAY --to DAY [--out PATH]` | What each instrument costs to keep working, per test it carries. |
| `report instrument-cost-pace --from DAY --to DAY [--out PATH]` | What keeping the bench alive cost each month, against the same month a year earlier. |
| `report instrument-downtime --from DAY --to DAY [--out PATH]` | Days each instrument was out of service in a window, worst first. |
| `report downtime-pace --from DAY --to DAY [--out PATH]` | Days lost to outages each month, against the same month a year earlier. |
| `report overdue --at INSTANT [--client CODE] [--matrix MATRIX]` | Tests past their due date that are not released. |
| `report billing-lag --from DAY --to DAY [--client CODE] [--out PATH]` | Days from the end of the work to the invoice, per client. |
| `report void-invoices --from DAY --to DAY [--out PATH]` | Invoices raised month by month, and how many of them were withdrawn. |
| `report void-reasons --from DAY --to DAY [--out PATH]` | Why invoices were withdrawn, month by month. |
| `report cancel-reasons --from DAY --to DAY [--out PATH]` | Why ordered tests were called off, month by month. |
| `report capacity --from DAY --to DAY [--out PATH]` | Tests ordered per working day, month by month. |
| `report instrument-load --from DAY --to DAY [--out PATH]` | Tests run on each instrument, month by month. |
| `report instrument-qc --from DAY --to DAY [--out PATH]` | How the controls came out on each instrument, the one that failed most first. |
| `report client-concentration --from INSTANT --to INSTANT [--top N] [--out PATH]` | Each client's share of what was invoiced in a window, largest first. |
| `report collection-rate --from DAY --to DAY [--client CODE] [--out PATH]` | How much of each quarter's billing each account actually paid. |
| `report contact-coverage [--out PATH]` | Which accounts nobody can ring, the biggest account first. |
| `report client-growth --from DAY --to DAY [--client CODE] [--out PATH]` | How each account's billing moved from one quarter to the next. |
| `report client-lifetime --at DAY [--quiet-months N] [--out PATH]` | Every client that has been invoiced, and how long it has been quiet. |
| `report client-price --from DAY --to DAY [--client CODE] [--out PATH]` | What each client pays per test, month by month. |
| `report client-price-drift --from DAY --to DAY [--client CODE] [--out PATH]` | Whether each client pays more or less for a test than the period before. |
| `report client-matrix --from DAY --to DAY [--client CODE] [--out PATH]` | What each client sends: the matrices their samples arrived as, and each one's share. |
| `report client-cancel --from DAY --to DAY [--client CODE] [--out PATH]` | How much of each client's ordered work was called off, the largest share first. |
| `report aliquot-usage --from DAY --to DAY [--out PATH]` | Aliquots taken from each month's intake, and how many were used. |
| `report aliquot-gap --from DAY --to DAY [--client CODE] [--out PATH]` | The aliquot parts no test took, the client with the most unused first. |
| `report amendments --from DAY --to DAY [--out PATH]` | Results entered month by month, and how many were amended after release. |
| `report amendment-methods --from DAY --to DAY [--out PATH]` | Which methods had their results amended, worst first. |
| `report aging --at DATE` | Outstanding invoices bucketed by days past due. |
| `report aging --at DATE [--client CODE]` | The same buckets for one account. |
| `report receivable-trend --at DAY [--days N] [--client CODE] [--out PATH]` | The money still owed at each month end, with the change on the month before. |
| `report receivables --at DATE [--client CODE] [--out PATH]` | What each client owed on a day, or one account's balance, written to a file when asked. |
| `report quote-expiry --at DAY [--days N] [--out PATH]` | Quotes still waiting for an answer whose validity closes inside the horizon. |
| `report quote-price-gap --from DAY --to DAY [--client CODE] [--out PATH]` | Whether the invoice billed what the quote promised, per client. |
| `report quote-invoice-lag --from DAY --to DAY [--client CODE] [--out PATH]` | How long each client waited between accepting a quote and being invoiced. |
| `report quote-lapsed --at DAY [--out PATH]` | Quotes whose validity passed while they were still marked as sent. |
| `report quote-concession --from DAY --to DAY [--client CODE] [--out PATH]` | What the quotes gave away against the catalog price of the same work. |
| `report quote-conversion --from DAY --to DAY [--out PATH]` | Quotes issued per client, and what each account did with them. |
| `report quote-funnel --from DAY --to DAY [--out PATH]` | Quotes issued month by month, with what became of them and at what rate. |
| `report quote-response --from DAY --to DAY [--out PATH]` | How long each client took to answer a quote, slowest first. |
| `report retention --at DAY [--days N] [--client CODE] [--out PATH]` | Samples still on the shelf past their retention period, the oldest first. |
| `report retention-summary --at DAY [--days N] [--client CODE] [--out PATH]` | The same list added up per matrix, the largest pile first. |
| `report sample-value --from DAY --to DAY [--client CODE] [--out PATH]` | What an average sample is worth to each account, month by month. |
| `report settlement-days --from DAY --to DAY --at DAY [--client CODE] [--min-days N] [--out PATH]` | How long each invoice of a window took to be paid, the slowest first. |
| `report stopped-clients [--out PATH]` | The accounts on hold or closed, what they still owe, and since when. |
| `report store-load --at DAY [--days N] [--horizon N] [--out PATH]` | What the store holds per matrix, and what falls due inside the horizon. |
| `report price-gap --at DAY [--client CODE] [--out PATH]` | What each account pays against the catalog, and how long that price has stood. |
| `report provision --at DAY [--rate BUCKET:PERCENT ...] [--client CODE] [--out PATH]` | What the overdue book is worth less than it says, bucket by bucket. |
| `report provision-movement --from DAY --to DAY [--rate BUCKET:PERCENT ...] [--out PATH]` | What the provision was, what it is, and which bucket moved it. |
| `report plan-shortfall --at DAY [--client CODE] [--out PATH]` | Installments a plan promised by a day that the money has not covered. |
| `report part-payments --from DAY --to DAY [--out PATH]` | Invoices settled in more than one payment, month by month. |
| `report payment-mix --from DAY --to DAY [--client CODE] [--out PATH]` | How each account pays, quarter by quarter, and each method's share of it. |
| `report plan-book --at DAY [--months N] [--client CODE] [--out PATH]` | The money the payment plans promise, month by month. |
| `report plan-schedule --at DAY [--months N] [--out PATH]` | What the plans promise each account, and when its next payment is due. |
| `report plan-history INVOICE_ID [--out PATH]` | Every arrangement one invoice has been on, and how each one went. |
| `report effort-share --from DAY --to DAY [--client CODE] [--out PATH]` | Each client's share of the bench against their share of the bill. |
| `report price-index --from DAY --to DAY [--client CODE] [--out PATH]` | What an average test costs each client, year by year. |
| `report site-effort --from DAY --to DAY [--client CODE] [--out PATH]` | Each monitoring site's share of the intake against its share of the bill. |
| `report site-revenue --from DAY --to DAY [--client CODE] [--out PATH]` | What each monitoring site was billed, year by year. |
| `report site-intake --from DAY --to DAY [--out PATH]` | How each monitoring site's samples arrived, month by month. |
| `report sites --client CODE --from INSTANT --to INSTANT [--out PATH]` | One line per monitoring site: samples, results assessed, passed, failed. |
| `report trend --client CODE --from INSTANT --to INSTANT` | Per site and per month: samples, assessed, passed, failed. Months without monitoring are left out. |
| `report compliance --client CODE --from INSTANT --to INSTANT [--site CODE]` | Every released result the client had in the window, judged against the permit limit that applied on its collection date; the failures are listed with the limit they broke. |

## `specima sample`

### `sample register --client CODE --code CODE --matrix MATRIX --collected-at INSTANT [--notes TEXT]`

Registers a sample in state `registered`. Matrices: `drinking_water`,
`surface_water`, `groundwater`, `wastewater`, `soil`, `sludge`, `air`, `waste`.
The instant must carry an offset (`2026-03-14T07:00:00Z`).

Exit: `0`; `2` unknown client, duplicate code, unknown matrix or a malformed
instant.

### `sample receive CODE --received-at INSTANT --temperature C --hold-hours N [--sealed/--unsealed] [--volume-ml N]`

Evaluates intake and records the decision. Accepted samples move to `received`;
rejected ones move to `rejected` with the reasons joined by commas in
`rejection_reason`. Both outcomes write a custody event.

Rejection reasons: `unsealed`, `temperature_out_of_range`, `hold_time_exceeded`,
`insufficient_volume`, `temperature_not_recorded`, `wrong_container`.

Exit: `0` when the decision was recorded (the JSON `accepted` field carries the
answer); `2` when the sample is not in `registered` (`SP-1004`).

### `sample certificate CODE`

The certificate of analysis for one sample: every released result with its
method, value and qualifier, the permit limit in force on the collection date,
the verdict against it, and who verified it. A result that is entered, verified
or under amendment is not on the certificate, and `--to FILE` writes it as a
delimited file.

### `sample assign-site CODE --site CODE`

Attaches a monitoring site to a sample that was registered without one, which is
what decides the permit limits its results are judged against. A released,
archived or disposed sample keeps the site it was reported under, and a site that
belongs to another client is refused.

Exit: `0` when the site is attached; `1` when the sample's state or the site's
client refuses it (`SP-1100`); `2` for an unknown sample or site.

### `sample split CODE --parts N [--volume-ml V]`

Splits a sample into `N` labelled aliquots (`A`, `B`, `C`, ...) with an optional
volume each. A rejected or disposed sample cannot be split, and a sample cannot
carry two aliquots with the same label. The split is audited.

Exit: `0` when the parts are created; `1` when the sample's state or its
existing labels refuse the split (`SP-1100`); `2` for an unknown sample or a
count outside 1-20.

### `sample aliquots CODE`

Lists the aliquots of one sample with the analyst who split them.

### `site list [--client CODE]`

Lists monitoring sites with the client they belong to, the matrix they are monitored
for, and how many permit limits are recorded against them. A site with a matrix and no
limits is a site whose results cannot be judged yet.

Exit: `0`; `2` for an unknown client code.

### `site show --site ID`

Shows one site with its client and every permit limit recorded against it, including
limits that have been replaced: a limit that stopped applying still explains the
decision that was made under it.

Exit: `0`; `2` for an unknown site.

### `report invoice-fate --from DAY --to DAY [--out PATH]`

The revenue report says what was invoiced and the aging report says what is still owed; neither says
how the book ended up. This groups each month's issued invoices by what became of them - paid in
full, part paid, still open, voided, written off or credited - with the count, the value and the
share of the month.

A write-off is read from the audit trail, which records the decision, and before the credit it
leaves, so an invoice written off is not merely counted as credited. The shares of a month add up to
the whole.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report invoice-size --from DAY --to DAY [--out PATH]`

A month's revenue can come from four large accounts or forty small ones, and the two months look the
same in every other total. This bands each month's issued invoices by size - under 1k, 1k-5k, 5k-20k
and 20k and above, in the currency's own units - and gives each band its count, its value and its
share of the month in basis points.

Drafts and voided invoices are left out because neither is money the office asked for, and the
rounding remainder is given to the largest band so a month's shares total exactly 10000.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report late-fee-candidates --at DAY [--client CODE] [--out PATH]`

`report late-fees` shows what was charged. Nothing showed what was not, so the decision to charge
interest could be postponed without anybody seeing what it was worth.

Each row is a client with the invoices past their due date that still owe money and carry no late-fee
entry, what they owe, the oldest due date and how late the worst of them is, the largest balance
first. The fee is read from the same audit entry the fee report reads, so the two cannot disagree.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report unbilled-by-method --at DAY [--client CODE] [--out PATH]`

`report unbilled` answers how much of whose money is sitting there, which is the account manager's
question. This answers the bench's: which method keeps producing work that never reaches an invoice,
because that is where a billing rule is missing - a test type the invoice builder skips, a price it
cannot resolve, a release the clerk cannot see.

Each row is one method with the count, the value and the wait of its oldest unbilled test, the
costliest method first. The release day, the value and the age follow `report unbilled`.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report unbilled-trend --at DAY [--days N] [--client CODE] [--out PATH]`

Released work no invoice has claimed is money already spent and not yet asked for. One month's figure
is a fact; six of them are a decision about the billing run, because a pile that doubles while the
work stays flat is a clerk who stopped and a pile that grows with the work is a busy month.

Each row is a month end with the unbilled tests, the clients behind them, their value and the change
on the month before, in money and in basis points. `--days` is how many month-ends back to read. A
month with an empty pile is a row of zeros rather than a gap, because a month with nothing waiting is
worth seeing.

Exit: `0`; `2` when the day is not a date, the number of months is not positive, or the client code
is unknown.

### `report unbilled-age --at DAY [--client CODE] [--out PATH]`

The unbilled report says how much money sits on released work and the per-test report says which
tests; neither says whether the pile is a week old or a year. This bands the unbilled money by the
days since each test was released - up to 30, 31 to 60, 61 to 90 and beyond - with the count, the value,
the oldest wait and the share of everything unbilled.

Work released a week ago is a billing run that has not happened yet; work released a year ago is a
dispute or a rule that has never worked.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report unbilled --at DAY [--client CODE] [--detail] [--out PATH]`

A released test is work the laboratory has done and can charge for. When it sits on no invoice line it
is money that exists and has not been asked for, and the revenue reports cannot show it: they read the
invoices, and this work is exactly what is missing from them.

Each row is a client with the released tests on no invoice, what they are worth, and the oldest
release among them with the days since. A test counts from the day its result was first released,
whatever its hold date. Its value is what `invoice build` would charge before tax, rush premium
included, so the two agree at month end. `--detail` lists the tests, oldest release first.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report sample-value --from DAY --to DAY [--client CODE] [--out PATH]`

Two accounts sending the same number of samples can be worth ten times apart, because one orders a
single field test and the other a full suite. This reads each month's ordered value against that
month's samples, per client, and states the value of an average sample in cents.

The value is what the tests were ordered at rather than what was later invoiced, so a month whose
invoice has not been raised yet still reads, and a cancelled test carries no value because the client
was not charged for it. Samples are dated by collection, which is the month the work belongs to.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report settlement-days --from DAY --to DAY --at DAY [--client CODE] [--min-days N] [--out PATH]`

DSO is an average, and an average hides the invoice that took four months behind twenty that took a
week. This lists the invoices issued in the window with the day each was settled and how long that
took, slowest first.

An invoice is settled when its last live allocation's payment arrived, the same rule `report
chase-effect` uses, so a reversed payment puts it back among the unpaid. An invoice still open on
`--at` is listed with its age so far and `settled` of `no`, which is the row the office acts on.
`--min-days` keeps only the invoices that waited at least that long.

Exit: `0`; `2` when a day is not a date or the client code is unknown.

### `report unapplied-by-client --at DAY [--client CODE] [--min-days N] [--out PATH]`

`report unapplied-age` lists the payments, which is what a clerk works through one at a time. This is
the figure the credit controller asks for: how much of whose money is sitting in the account, how
long the oldest of it has been there, and how many payments it took to build up.

Each row is a client with the payments, the money, the age of the oldest and the newest of it, the
largest balance first. `--min-days` keeps only the accounts whose oldest money is at least that old,
which is the chase list. Money received after the report day is not counted, so a month-end reading
stays what it was on the day.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report chase-effect --from DAY --to DAY [--client CODE] [--out PATH]`

`report reminders` is the log read back one reminder at a time. This is the same window added up per
account, which is the question the office asks when it decides who to ring rather than write to: an
account that pays two days after every reminder and one that has never paid after one look the same
in a list of reminders sent.

Each row is a client: the reminders sent, the invoices they were about, the ones settled afterwards,
the ones still open, the share paid in basis points and the mean days from the reminder to the
payment. Accounts with something still open come first.

Exit: `0`; `2` when the window ends before it starts or the client code is unknown.

### `report credit-headroom --at DAY [--breached] [--out PATH]`

A ceiling is only visible where it is enforced, at the moment an invoice is refused, so an account
close to its limit is invisible until the next invoice fails. This reads the same exposure the
refusal reads, against the same ceiling, and says how much room is left before the office has to
make a decision.

Each row is an account with a ceiling: the limit, what it owes on the day, the room left, the
overage when it is past, the share of the ceiling used in basis points, and a state of `over`, `at
limit` or `within`. Breached accounts come first. `--breached` keeps only those. An account with no
ceiling is not listed, because it has no headroom to report.

Exit: `0`; `2` when the day is not a date.

### `report payment-mix --from DAY --to DAY [--client CODE] [--out PATH]`

The receipts reports say how the laboratory's money arrived in total; none of them says how one
client pays. This states, per account and quarter, the receipts of each method, the money and the
method's share of that account's quarter, the largest method first.

An account paying by card costs a fee on every invoice and one paying by transfer costs nothing, so a
change in the mix changes what the money is worth after the bank has taken its share. A reversed
payment is not money that arrived and is left out.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report part-payments --from DAY --to DAY [--out PATH]`

The aging report says what is still owed. It cannot say whether a client pays late once or pays in
five pieces over three months, and the difference matters: one client needs a reminder, the other
needs a payment plan, and the two look the same in an overdue balance.

Each row is a month of issue and a client, with the invoices issued, the ones settled by more than
one payment, the payments made against them, the share paid in pieces and the payments per invoice,
both in basis points. A draft was never sent and is in neither figure.

Exit: `0`; `2` when the window ends before it starts.

### `report container-mix --from DAY --to DAY [--out PATH]`

The intake report counts samples; this counts what they came in. The kind decides what the laboratory
can still do with the sample, and a container that arrives without a preservative is a sample whose
hold window started when it was filled rather than when it arrived.

Each row is a month and a container kind, with the containers, the samples they came on, the ones
with no preservative recorded, and the kind's share of its month in basis points. The month is the
month the sample was received; a container on a sample with no receipt date is not counted.

Exit: `0`; `2` when the window ends before it starts.

### `report client-growth --from DAY --to DAY [--client CODE] [--out PATH]`

The revenue reports say what each client was billed and none of them says whether that is more or
less than the quarter before. This reads each account's quarters in the window and states the change
against the quarter immediately before it in basis points, so a fall from 40,000 to 30,000 and a fall
from 4,000 to 3,000 read the same.

A client's first quarter in the window carries no comparison rather than a zero, and a quarter the
account was not billed in is not invented: the rows are the quarters that exist, in order.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report client-matrix --from DAY --to DAY [--client CODE] [--out PATH]`

`report matrix-mix` reads the whole laboratory and `report client-lifetime` reads an account since
its first sample; neither says what an account actually sends, which is what a renegotiation starts
from. This reads the samples received in the window per client and per matrix, and states for each
pair how many arrived, how many tests they carried, and the matrix's share of that client's samples
in basis points. An account that sends one kind of work reads as a single row at ten thousand, and
that is the finding: there is nothing else to price.

Rows come client by client, the largest pile first inside each. A client that received no sample in
the window is not listed.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report client-price --from DAY --to DAY [--client CODE] [--out PATH]`

Two clients sending the same work can be paying very different prices, and the revenue report cannot
say so: it totals what was invoiced, which mixes a big month with a cheap one. This reads the ordered
tests, so the average is per test rather than per invoice, and a client whose price has quietly
drifted down shows up before the year does.

Each row is a month and a client, with the tests ordered, what they came to, how many were rush, and
the mean price per test in cents. A cancelled test was never billed and is left out.

Exit: `0`; `2` when the window ends before it starts or the client code is unknown.

### `report rework-methods --from DAY --to DAY [--out PATH]`

A requeue is a run that stopped: the test is still owed, it just lost its place. `report
requeue-reasons` says why in the words of the person who asked; this says which method keeps paying
for it. A method whose tests are requeued every other week is either being scheduled against an
instrument that is not free or is being run by people who have not been shown it.

The window is read on the day the test was ordered and the requeues counted are the ones recorded
inside the same window, so a test ordered in March and requeued in June does not make March look
worse than it was. Each row is a method with the tests ordered, the ones requeued, how many requeues
that took, and the share in basis points.

Exit: `0`; `2` when the window ends before it starts.

### `report rejection-pace --from DAY --to DAY [--client CODE] [--out PATH]`

A rejected sample is money the laboratory had priced and did not earn: the tests were ordered, the
price was agreed, and the sample arrived unfit. A month of that value says nothing on its own because
the work is seasonal, so each row is a month read against the same month a year earlier: the rejected
samples, what their tests were worth, the same month last year and the change in basis points.

The value is the ordered price of the tests on the rejected samples, which is what would have been
billed had the sample been accepted. A month that lost nothing a year ago has no change.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report rejection-value --from DAY --to DAY [--client CODE] [--out PATH]`

A rejection costs more than the paperwork: the tests were ordered, the price was agreed, and the
sample arrived unfit. This reads each client's rejected samples against everything ordered on their
samples in the same month and states what was lost and what share of the work it was, the worst month
first.

The value is the ordered price of the tests on the rejected samples, which is the revenue that would
have been billed had the sample been accepted. A cancelled test is worth nothing on either side, and
samples are dated by collection.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report rejection-reasons --from DAY --to DAY [--client CODE] [--out PATH]`

`report rejections` names the reason that accounts for most of a month and stops there, which hides
the second and third reason. A month where one courier explains two thirds of the rejections and the
rest are scattered is a different problem from a month where every rejection is the same
preservative.

Each row is a month and a reason, with the samples turned away and the reason's share of the month in
basis points. A rejection recorded without a reason is kept as `not recorded` rather than dropped.

Exit: `0`; `2` when the window ends before it starts or the client code is unknown.

### `report bench-value --from INSTANT --to INSTANT [--out PATH]`

Turnaround says how long a method takes; `report revenue-method` says what it billed. Neither decides
anything alone, and this divides them: the cents one bench hour of each method brings in, ordered so
the methods worth repricing are at the top.

The minutes are read from released results, weighted by how many results each method-analyte
carried, and the money from the invoice lines that named a test. A method with released work and no
billing in the window leaves the hourly column blank rather than printing a zero, because nothing was
billed and that is a different complaint from being cheap.

Exit: `0`; `2` when an instant has no offset or the window ends before it starts.

### `report effort-share --from DAY --to DAY [--client CODE] [--out PATH]`

Two clients sending the same number of samples are not the same load: one orders a single parameter
and the other a full suite. This sets each client's share of the tests ordered against their share of
the billing, both in basis points of the window's total. Each row is a client with the tests, their
share of the bench, the billing, their share of the money and the gap between the two.

Below zero is the account carrying more of the bench than it pays for, which is the one to reprice;
above zero is the account paying for capacity it does not use. A client code narrows the rows, not
the shares: the percentages stay shares of the whole laboratory.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report price-index --from DAY --to DAY [--client CODE] [--out PATH]`

A client's bill moves for two reasons: they order more work, or the work they order costs more. The
revenue reports show the first and hide the second, because a year of growth at a falling price looks
exactly like a year of flat volume. Each row is one client and one year: the tests ordered, what they
came to, the price of an average test, and the change against the year before in basis points.

The price is the ordered price the client agreed, so a month whose invoice has not been raised yet
still reads. A client read in a single year has no change, and a cancelled test is left out because
nobody was charged for it.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report site-effort --from DAY --to DAY [--client CODE] [--out PATH]`

A monitoring client is several accounts inside one, and the work is not spread evenly: the site on a
quarterly permit sends one sample, the discharge consent sends twelve a year with a full suite on
each. This sets each site's share of the samples received against its share of the billing, both in
basis points of the window's total, with the samples, the money and the gap on the row.

Below zero is the site carrying more intake than money, which is the one to reprice or drop from the
visit round. A site that was billed and sent nothing in the window still appears, because that is the
site paying for capacity it does not use.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report receivable-trend --at DAY [--days N] [--client CODE] [--out PATH]`

A receivable figure on one day is a photograph: the office cannot tell a month that has not been
chased from a year that has been slipping. Read at the end of every month it becomes a direction.
Each row is a month end with the invoices still open, what they owe, how many are past their due date
and the change on the month before, in money and in basis points.

The balance is the aging report's own - total less paid less credited, as it stood on that day - so
the two tables agree. `--days` is how many month-ends back to read, and a month with nothing owed is a
row of zeros rather than a gap.

Exit: `0`; `2` when the day is not a date, the number of months is not positive, or the client code
is unknown.

### `report site-revenue --from DAY --to DAY [--client CODE] [--out PATH]`

A monitoring client is not one account but a set of sites, and each carries its own permit, its own
sampling rhythm and its own bill. The site reports say how each site's samples arrived and whether
its results fit the permit; this says what the site is worth, which is where a renewal conversation
starts.

Each row is one client, site and year with the samples billed and what they came to, the richest site
of the year first. A line with no sample behind it - a callout charge, a late fee - belongs to the
client rather than a site and is not counted.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report site-intake --from DAY --to DAY [--out PATH]`

`report sites` counts what the results said; this counts what the intake said. A site whose samples
arrive late and unsealed costs the laboratory a rejection and a phone call every month, and the two
numbers together are what turns that from a complaint into a conversation.

Each row is a month and a site, with the samples received, the ones rejected, the rejection share in
basis points, and the mean days between collection and receipt. Only samples that name a site are
counted: a client who sends everything to the front desk has no site to compare.

Exit: `0`; `2` when the window ends before it starts.

### `report quote-concession --from DAY --to DAY [--client CODE] [--out PATH]`

A quote is where a price is really agreed, and the concession disappears afterwards: the invoice is
built from the quote, so the office sees what was charged and never what the catalog would have
charged for the same lines. This prices every quote issued in the window against the catalog price of
its own method-analyte pairs, per client, with the concession in cents and in basis points.

A quote above the catalog reads as a negative concession, drafts are left out because no client saw
them, and the widest concession comes first.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report quote-price-gap --from DAY --to DAY [--client CODE] [--out PATH]`

A quote is the price a client agreed to, and the invoice that follows it should be that number with a
date on it. When it is not, the client is holding a signed offer and the laboratory has billed
something else, and nobody notices until the statement goes out. Each row is one client: the quotes
billed, what they promised, what was invoiced, the difference in money and in basis points of the
quote.

Billing below the offer reads negative, which is a concession nobody recorded; above reads positive,
which is a charge the client never agreed to. Only invoices that name a quote are compared, and void
or draft invoices are left out because neither is money owed.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report quote-invoice-lag --from DAY --to DAY [--client CODE] [--out PATH]`

A quote is accepted and then the invoice waits: the work is ordered, the samples arrive, the month
closes, someone remembers. This measures the gap a client feels - the days between their yes and the
document that asks to be paid - one row per accepted quote in the window, oldest answer first.

An accepted quote nobody has invoiced is a row with an empty invoice and no days, so the money
waiting to be asked for is visible rather than missing from the report.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report quote-conversion --from DAY --to DAY [--out PATH]`

`report quote-funnel` gives the month a rate. A month-level rate hides the book: an account that
accepts everything and one that accepts nothing cancel out in the same figure.

Each row is a client over the quotes issued in the window, with the quotes sent, accepted, declined
and expired, the value on each side, and the conversion share in basis points, the accounts that
accepted the most value first. A draft was never sent and is in neither report.

Exit: `0`; `2` when the window ends before it starts.

### `report stopped-clients [--out PATH]`

Putting a client on hold is a credit stop: no new work, but everything already under way is still
billed. `client list --status on_hold` shows the accounts; this shows what each stop is worth.

The stop date is read from the audit entry the status change wrote, because the client row carries
only the status it holds now. An account stopped before the audit trail began shows an empty date
rather than an invented one. Accounts are listed by what they owe, largest first, and the footer
adds the money the stopped book still holds.

Exit: `0`.

### `report extension-reasons --from DAY --to DAY [--out PATH]`

`report hold-extensions` says how often the bench runs out of hold time; this says why, in the words
the person asking typed. A reason that keeps coming back is either a method whose hold window is
too short for the queue or a client whose samples arrive late, and the two need different answers.

Each row is a month and a reason, with the requests, the approved and refused counts, the hours
asked for, and the share granted in basis points.

Exit: `0`; `2` when the window ends before it starts.

### `report quote-response --from DAY --to DAY [--out PATH]`

`report quote-funnel` counts the answers; this times them. A client who answers in two days and one
who answers after three weeks look the same in a win rate, and the second is the reason the work
arrives late or not at all.

The decision date is not a column on the quote: accepting or declining writes an audit entry, so it
is read from there. Each row is a client over the quotes issued in the window, with the quotes
decided, the ones still waiting, and the mean and worst wait in days, slowest first.

Exit: `0`; `2` when the window ends before it starts.

### `report contact-coverage [--out PATH]`

The contact list is only worth keeping if somebody checks it. An account with no contact at all is
the one where a sample arrives unsealed and the first call goes to the billing inbox; an account
whose only contact has no phone and no email is the same problem with a name attached.

Each row is one client: the contacts it carries, how many of them can be reached at all (a phone
or an email), the name of the one to ring first, and what the account has been invoiced over its
life, so a gap on a large account reads louder than a gap on a small one. Accounts with nobody to
ring come first.

Exit: `0`.

### `report requeue-reasons --from DAY --to DAY [--out PATH]`

A requeue is the run that stopped, not the client's change of mind: the test is still owed, it just
lost its place. `report cancel-reasons` covers work called off; this covers work that came back.

Each row is a month and a reason, with the tests it put back, what those tests were worth, and the
reason's share of the month by count in basis points. Reading it month by month says whether the
bench is losing work to instrument failures, to staffing, or to runs started by mistake.

Exit: `0`; `2` when the window ends before it starts.

### `report rush-pace --from DAY --to DAY [--client CODE] [--out PATH]`

A month of rush billing says very little, because the premium moves with the work and the work is
seasonal. Each row is a month with the premium billed, the ordinary billing beside it, the premium's
share of the month in basis points, the same month a year earlier and the change in the premium. A
desk that is quietly discounting the queue-jump shows up here as a falling share rather than as a
busy month.

A month with no premium a year ago has no change rather than a full one, because there is no figure
to be a percentage of.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report rush-revenue --from DAY --to DAY [--client CODE] [--out PATH]`

The test line includes the rush premium. For each rushed test, subtract its agreed
base price from the net charge. A 37.50 line for a 25.00 test contributes 12.50.
The account, pace and method reports use the same amounts. Issues, voids, quantity
corrections and line credits count on their own dates. A partial line credit reverses
the corresponding share of the premium, rounded half up on cumulative credits.
A credit against the whole bill cannot be assigned to a test.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report rush-method --from DAY --to DAY [--out PATH]`

`report rush-share` says how much of each client's work is rushed, `report rush-pace` reads the
premium month by month and `report rush-revenue` says what it was worth per account. None of them
says which methods the premium comes from, and that is what the rota turns on: a method whose tests
are rushed more often than the rest is a method whose turnaround is too long for its clients.

Each row is a method with the tests ordered in the window, how many were rushed, the rush share in
basis points, and the premium billed in the window. Test counts use the order date.
The money follows the same posting dates as `rush-revenue`.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report rush-share --from DAY --to DAY [--out PATH]`

The rush flag on an ordered test is a promise: the work jumps the queue and the price carries the
premium. A client whose tests are all rush is not a client with an emergency, it is a client whose
due dates are set that way, and the desk should know that before it quotes the next batch.

Each row is a month and a client, with the tests ordered, the rush ones, the rush share by count
(`rush_bp`) and by value (`rush_value_bp`). The value share is the one that matters, because rush
lines are priced higher and a count-only reading understates them.

Exit: `0`; `2` when the window ends before it starts.

### `report instrument-revenue --from DAY --to DAY [--client CODE] [--out PATH]`

Cost per test answers half of whether an instrument earns its place; this is the other half. Each
invoice line that came from a test is followed back through its method to the instrument that
produced it, per instrument and year, and the money is divided by the tests so the earning can be
read against the cost.

A line with no test behind it has no instrument and stays out. Only invoices the office actually
raised count, so a draft proposal and a void invoice are both left out.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report instrument-payback --from DAY --to DAY [--out PATH]`

The cost report and the revenue report each answer half of the capital question. This puts both on
one row per instrument in the same window: the tests it carried, what it earned, what it cost to keep
working, the difference, and the earnings as a percentage of its own upkeep. Cheapest first, so the
machines to question are at the top.

A machine that cost money and earned none shows a percentage of zero, because there is a number to
divide. A machine with no cost in the window leaves the column blank, since there is nothing to
measure against.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report instrument-cost --from DAY --to DAY [--out PATH]`

The maintenance report says what an instrument cost in a window and the instrument-load report says
how much work it carried; neither divides one by the other, and the division is the number that
decides whether an instrument earns its place. This states the service cost, the tests carried and
the cost of one test, the most expensive test first.

Costs are read by the day the service started and work by the day the run started, both inside the
window. An instrument with cost and no work carries its whole cost as the cost of a test, which is
the honest reading: the money was spent and nothing was carried.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report instrument-cost-pace --from DAY --to DAY [--out PATH]`

Maintenance arrives as visits: a service contract, a repair, a calibration. A month's bill is a fact
rather than a trend, and the quarter it lands in is usually the quarter the instrument broke. Read
against the same month a year earlier it answers the question the capital plan turns on: whether the
bench is getting more expensive to keep alive. Each row is a month with the service windows, what
they cost, the same month a year earlier and the change in basis points.

A window that opens or closes mid-month still counts its whole month, because the month is the unit
being compared. A month that cost nothing a year ago has no change rather than a full one: there is
no figure to be a percentage of. The footer adds the cost of every month in the window.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report downtime-pace --from DAY --to DAY [--out PATH]`

`report instrument-downtime` says which instrument cost the bench the most days in a window. That is a
list, not a trend, and downtime is seasonal: the calibration round and the summer load fall in the same
months every year. This reads each month against the same month a year earlier, with the instruments
that stopped, the jobs they held up, the days lost, the longest outage and what it cost.

A window that opens or closes mid-month still reads the whole month. A month with no outage a year ago
has no change rather than a full one. The footer adds the days lost across the months shown.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report instrument-load --from DAY --to DAY [--out PATH]`

`report capacity` says how full the bench was; this says what filled it. Each row is a month and
an instrument, with the tests that ran on it and its share of the month in basis points, so a
month that looks short of capacity can be read as one machine working flat out.

A method with no instrument on file is kept as its own `none` row rather than dropped: work that
nobody can say where it ran is a fact about the catalogue, and hiding it would make the shares add
to less than the month.

Exit: `0`; `2` when the window ends before it starts.



### `report hold-trend --at DAY [--days N] [--client CODE] [--out PATH]`

The hold-value report prices the requests made in one window, which says whether the queue is a
paperwork problem today and cannot say whether it has been growing all quarter. Each row is a month's
own requests: the tests held, the clients behind them, how many were still undecided, what they were
ordered at, and the change on the month before.

`--days` is how many month-ends back to read. A month with nothing held is a row of zeros rather than
a gap, because that is the month the busy ones are compared against.

Exit: `0`; `2` when the day is not a date, the number of months is not positive, or the client code
is unknown.

### `report hold-value --from DAY --to DAY [--client CODE] [--out PATH]`

A hold-time extension is the laboratory buying time, and some requests sit undecided for days. This
says what is waiting behind them, per client: the tests held, how many are still undecided, and the
price they were ordered at. A supervisor reads it to tell a paperwork queue from a week of billing.

A test counts once however many extensions it took. A released test is waiting on nothing and a
cancelled one was never going to be billed.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.
### `report qc-loss --from DAY --to DAY [--out PATH]`

A run that fails its controls produces no reportable result: the work is repeated, the instrument
time is spent again and the due date is bought back with overtime. This prices those runs. The value
of a failed run is the ordered price of the tests it carried, which is what the laboratory would
have billed had the run stood.

A run counts once however many of its controls failed, and a test cancelled out of a run was not
lost work, so neither inflates the figure.

Exit: `0`; `2` when a day is not a date or the window runs backwards.
### `report price-drift --from DAY --to DAY [--out PATH]`

The catalogue carries a price and each account carries its own negotiated one, so the price a test was
billed at is a fact of the invoice rather than of the price list. `report price-index` reads the price
lists; this reads what was actually charged. Each row is a method and a quarter with the tests billed
and the average price of one of them, which is the figure a commercial review compares from quarter to
quarter.

The figure includes rush amounts inside test lines. Separate charges and credit notes
are excluded.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report analyte-mix --from DAY --to DAY [--out PATH]`

`report matrix-mix` says what kind of sample came in and `report method-volume` says which methods
ran; neither says which analyte the work was about, and that is the list a laboratory orders its
reagents against. One nitrate determination a week is a different purchase from two hundred, and the
same method can carry both.

Each row is an analyte on a method, with the tests ordered in the window, the samples behind them,
what those tests were billed at, and the analyte's share of the window's test billing in basis
points. Test lines include any rush premium. A void reverses the amount on the void date. The analyte that earned most comes first.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report analyst-mix --from DAY --to DAY [--out PATH]`

`report verification-lag` answers whose queue is longest. This answers the other half: what the team
did in the window, split by the kind of work. Each row is a person with the samples they took in at
the counter, the results they entered, the results they checked and the runs they started, and the
four added up, the busiest first. A person whose window is all hand-overs is on the counter, one whose
window is all entries is at the bench, and a team where nobody checks anything is a finding the
totals hide.

The counts come from the actor recorded on each row, so a person who signed work under two names is
two people here, exactly as in the audit trail. The footer adds the work items across the people
shown.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report chain-dwell --from DAY --to DAY [--out PATH]`

`report tat` measures the whole clock from receipt to release and `report receipt-lag` measures the
courier, which is before the laboratory's work starts. The laboratory's own days are two stretches
with different owners: from the sample arriving to its first result being entered is the bench, and
from that entry to the check that signs it off is the reviewing desk. Six days is a different problem
when five of them are the bench from when five are the desk.

Each row is a client over the samples received in the window: how many arrived, the mean days on the
bench, the mean days at the desk, the worst run through both and how many are still waiting for a
check. A sample with no result yet has no bench figure but counts in the sample total, and a sample
with no receipt time is left out because it was never booked in. The worst run comes first, then the
client code.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report qualifier-mix --from DAY --to DAY [--out PATH]`

A result carries a value and a qualifier, and the qualifier is where a method's limits show up. A
non-detect says the analyte sat below what the method can see, an estimate says it sat between the
limits, and a rejected one says the reading could not be used. A method whose output is mostly
non-detects is being asked for something it can barely see, and a method that keeps estimating is
running close to its lower limit; both are conversations with the client, and neither shows in a
report of values.

Each row is a method with the results recorded in the window, the three qualifiers counted, the
results that needed a dilution, and the non-detect share in basis points so two methods of different
sizes compare. The highest non-detect share comes first, then the method code.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report matrix-mix --from DAY --to DAY [--out PATH]`

`report volume` says how many samples came through and `report revenue` says what the month earned.
This says what the work was. A month of drinking water is a month of cheap tests run in bulk, and a
month of soil is fewer samples carrying more tests each and a longer bench time, so the mix decides
the rota and the reagent order before either is written.

Each row is a matrix over the samples received in the window: how many arrived, how many tests they
carried, the tests per sample, what those tests were billed at, and the share of the window's billing
in basis points. Test lines include any rush premium. A void reverses the amount on the void date.
The matrix that earned most comes first.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report method-readiness [--out PATH]`

A method is a row in the catalogue, an analyte list, an instrument it runs on, a control material
whose limits gate its runs and a price for each analyte, and each of those is set up separately. A
method missing one of them looks normal in the catalogue until somebody orders a test on it: the run
has nowhere to go, the controls cannot judge it, or the invoice carries a zero.

Each row is a method with the analytes it covers, the instrument it is bound to, how many of its
analytes have a control limit to judge a run against, how many are priced at nothing, and the three
added up. A method bound to no instrument shows a dash rather than an empty cell. The methods with
the most gaps come first, so the list opens on the setup work rather than the healthy catalogue, and
the footer says how many of them carry a gap at all.

Exit: `0`.

### `report intake-weekday --from DAY --to DAY [--out PATH]`

The intake reports count what arrived over a window, which is the figure the month needs. Staffing a
bench needs a different one: the shape of the week. A laboratory that takes most of its samples on
Monday and Tuesday has to be ready on Monday morning, and one that takes them evenly across five days
can run a flat rota.

Each row is a day of the week with the samples received on it, the tests they carried and the share
of the window's samples in basis points. The week runs Monday to Sunday whatever the locale, and a day
on which nothing arrived is left out rather than shown as a zero row. The busiest day comes first.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report courier-lag --from DAY --to DAY [--horizon-days N] [--out PATH]`

`report receipt-lag` measures the days between collection and receipt per client, which is the figure
the client is shown. The client is not the one carrying the box: each receipt in the chain of custody
names a counterparty, and grouped by that name the same days say which hand-over to chase and which
one never runs late.

Each row is a counterparty with the receipts it signed, the days from collection to receipt on the
samples it brought, the mean and the worst, and how many of them came in after the horizon, which
defaults to three days. A receipt with no counterparty written on it is grouped under a dash rather
than dropped, because an unsigned hand-over is itself a finding. The slowest mean comes first, and
the footer counts the hand-overs past the horizon.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the horizon is not a count.

### `report intake-condition --from DAY --to DAY [--out PATH]`

`report rejections` covers the samples that were turned away. This covers the rest of the intake: the
samples booked in with no temperature written on them, or in a container that arrived unsealed.
Neither stops the work, and both are what the chain of custody is asked about when a number is
challenged, so a client whose samples arrive like that every week is worth a conversation.

Each row is a client over the samples received in the window: how many arrived, how many had no
temperature recorded, how many came unsealed, how many were rejected outright, and the share of the
window's samples that carried either condition in basis points. A sample with both counts once in
the share, so the figure is the samples to ask about rather than the faults found. The highest share
comes first.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report run-size --from DAY --to DAY [--out PATH]`

A run is the unit the bench pays for: one instrument session, one set of controls, one analyst's
attention. A method that runs twelve tests at a time spreads that cost over twelve results, and the
same method run one test at a time pays it twelve times over. The count per run is a cost figure as
much as a planning one, and it is invisible in a report of tests or of runs.

Each row is a method with the runs started in the window, the tests those runs carried, the mean per
run, the largest and the smallest, and how many runs carried a single test. A run with no test
attached counts as the smallest of all rather than being dropped, because a run that was opened and
left empty is bench time that bought nothing. The methods with the most single-test runs come first,
and the footer adds them across the methods shown.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report unguarded-runs --from DAY --to DAY [--out PATH]`

A run is only as good as the controls that gated it: the method's own QC material, measured beside the
samples, is what makes its results defensible. `report run-verdicts` counts how those controls came
out, which quietly assumes there was one. A run that finished with no control recorded has no verdict
to count, and its results went out on nothing.

Each row is a method with the runs it completed in the window and how many of them carried no control
result, with the share in basis points. A run still in progress is left out, because its controls may
yet be recorded, and a run that was aborted is not a result and is left out too. The method with the
highest share comes first, and the footer adds the runs with no control across the methods shown.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report method-drift --from DAY --to DAY [--out PATH]`

`report method-volume` says how many tests each method carried in a window. The figure that moves a
rota, a reagent order or a training plan is the change: a method that went from a tenth of the work to
a quarter needs capacity it did not have, and one that halved leaves a bench idle.

Each row is a method with the tests it carried in the window, the tests it carried in the period of
the same length immediately before, the two shares in basis points and the change between them. A
method that was not run before shows its whole share as growth, and one that is not run now shows its
whole share as a fall. The biggest riser comes first, and the footer adds the tests across the methods
shown.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report hold-usage --from DAY --to DAY [--out PATH]`

Every method-analyte carries a hold time: the hours after collection in which the sample is still
sound. The hold reports count the extensions asked for when that time runs out, and none of them says
how close the ordinary work runs to the limit, which is the figure that predicts the extension. A
method whose results land on the last day of its hold is one busy week from a queue of requests.

Each row is a method with the results entered in the window, the mean days from collection to entry,
the mean hold its analytes allow in days, the share of it used in basis points, and how many results
were entered after the hold had run out. The method running closest to its limit comes first, and the
footer counts the results past the hold across the methods shown.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report client-turnaround-drift --from DAY --to DAY [--out PATH]`

`report tat` measures one window against the target the laboratory set itself, and
`report chain-dwell` splits a window between the bench and the desk. Neither says whether the same
client is being served faster than a month ago, which is the question an account manager is asked
after a complaint.

Each row is a client with the samples checked off in the window, the mean days from receipt to the
check, the same mean for the window of equal length immediately before, and the change in tenths of a
day. A client with no checked sample in the earlier window shows its whole mean as a change, and one
with none now has nothing to compare and is left out. The client that slowed most comes first, and
the footer adds the samples checked across the clients shown.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report run-verdicts --from DAY --to DAY [--out PATH]`

`report qc-loss` prices the runs that failed and `report qc-chart` shows how far each point sat from
its mean; neither says how often a method warns. A method whose controls pass every time is under
control, one that warns every other run is drifting and has not failed yet, and the second is the one
to look at before it becomes the first kind of report. This counts the control verdicts recorded in the
window, per method, with the shares that warned and failed in basis points so two methods of different
sizes compare.

The method that fails most comes first, then the one that warns most. The footer adds the controls that
failed across the methods shown.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report permit-limits --at DAY [--site CODE] [--out PATH]`

A permit limit is written for a site and an analyte with a date it starts and sometimes a date it ends,
and the compliance report judges results against the limit in force on the collection date. That leaves
the limits themselves out of sight: which ones are live today, when each started, and how much released
work has been measured against it. This states the limits in force on the day, one row per site and
analyte, with the comparison, the value, the window and the number of released results collected while
that limit was in force.

A limit that has never judged anything is worth a look before the next monitoring round, and so is one
that is about to end. `--site` reads one monitoring site on its own.

Exit: `0`; `2` when the day is not a date or the site code is unknown.

### `report custody-gaps --from DAY --to DAY [--client CODE] [--out PATH]`

The chain of custody is what the laboratory stands on when a number is challenged: the sample arrived,
somebody signed for it, and every hand-over after that is written down. A sample can reach a released
result without that first entry, and the certificate then carries a value whose arrival nobody signed
for. This states the samples collected in the window with no receipt in their chain, the released ones
first.

The `trail` column separates the two findings: `no custody entry` is a sample nothing was ever written
about, and `N entries, no receipt` is a trail with hand-overs and no arrival. A rejected sample is out
of scope, because it was turned away rather than reported.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report stale-drafts --at DAY [--days N] [--client CODE] [--out PATH]`

A draft invoice that nobody issued and a quote that nobody answered are both work that has been
started and left: the laboratory has priced something and the price is going stale while the client
waits or the period closes. The invoice list and the quote list each show their own side, and neither
says how long a document has been open. This states the documents older than the age, the oldest
first, with the days they have been open and what they are worth.

`--days` is how old a document must be to count, 30 by default. A sent quote counts as open because it
is a live offer, and a draft quote counts because a price nobody was given is still work nobody
finished. An issued invoice is not a draft and is not on the list.

Exit: `0`; `2` when the day is not a date, the age is not a whole number, or the client code is
unknown.

### `report verification-lag --from DAY --to DAY [--out PATH]`

A result is worth nothing until somebody checks it: the report a client receives carries verified
values only, and a result sitting unverified holds up the sample, the invoice and the client.
`report overdue` says which samples are late; it does not say whose desk they are on. This groups the
results entered in a window by the person who entered them and states how many were checked, how many
are still waiting, how long the checked ones took and how old the oldest waiting one is.

The person with the longest queue comes first, because that is the queue to clear before the morning's
work. The average is taken over the checked results only, since a result still waiting has no duration
yet. The footer adds the results waiting across the analysts.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report qc-material-life --from DAY --to DAY [--out PATH]`

A control lot is bought in one go and used until it expires, and the two numbers that decide whether
the next month is covered are how long the current lot has left and how fast it is being used up.
`report qc-expired` names the results taken past the date; this says how far a lot went. Each row is a
lot with its first and last use in the window, the days it spanned, the runs it judged, the days of
shelf life left at the end of the window, and whether it expired inside it, the lot closest to expiry
first.

A lot that was not used in the window is not listed, because the report is about how the lots in use
are holding up rather than the whole stock.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report qc-warn-streak --from DAY --to DAY [--out PATH]`

A warning is a point outside two standard deviations, and one of them is noise: the run is still fit
to report. A run of them is a method drifting, and the verdict counts hide it, because three warnings
out of thirty reads as a tenth of the work whether they were spread over a quarter or fell in one
week. This reads the controls recorded in the window in the order the runs were created and states,
for each method, how many controls were recorded, how many warned, how many failed, and the longest
run of consecutive non-pass verdicts. The method with the longest streak comes first, then the most
failures.

A method that recorded no control in the window is not listed.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report instrument-dependency --at DAY [--days N] [--out PATH]`

An instrument carries a set of methods, and every method that needs it stops when it does.
`report instrument-load` says how much work each instrument carried and `report instrument-downtime`
says how long it was out; neither answers the question a planner asks before a repair is booked: which
methods go quiet, and how much promised work is waiting on them. This reads each instrument with the
methods it carries, the open tests on those methods that fall due inside the horizon and the accounts
behind them, the most promised work first.

`--days` is the horizon, 14 by default. A test that is released or cancelled is no longer promised and
is not counted, and an instrument that carries no method still reads, with zeroes, because a spare
instrument is an answer too.

Exit: `0`; `2` when the day is not a date or the horizon is not a whole number.

### `report instrument-idle --from DAY --to DAY [--out PATH]`

`report instrument-load` says how many tests an instrument carried and `report instrument-downtime`
says how many days it was in pieces; neither says the number the capital plan turns on, which is how
many days it stood there doing nothing at all. This measures the window in days, takes the days with a
run started on them and the days it was down, and states what is left: the idle days and the share of
the window the instrument was working, the most idle first.

A day with a run on it counts as busy whether the run was long or short, because the question is
whether the bench needed the instrument rather than how hard it worked while it had it. A day down is
not a day idle: an instrument in pieces was needed and could not work.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report dilution-limit --from DAY --to DAY [--out PATH]`

A sample that had to be diluted reports its result multiplied back up, and the price of the dilution is
a reporting limit multiplied by the same factor: a tenfold dilution on a method that reports to 0.1
reports to 1.0. When that diluted limit is above the permit limit for the analyte the result cannot
prove anything, and the certificate carries a number that reads as compliance without being evidence
of it. This states those results, with the dilution, the limit the method reports to after it, the
permit limit in force on the collection date and the gap between them.

Only a released result is read: an entered value is not yet the laboratory's answer. Only a `max`
permit limit is compared, because a diluted minimum is a different argument. A sample with no site has
no limit to clash with, and `unit_matches` says whether the method and the permit are stated in the
same unit, which is worth a look before the figure is believed.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report qc-expired --from DAY --to DAY [--out PATH]`

A control material carries a lot and an expiry date, and a result from an expired lot says nothing
about the bench: the value may be right and the control still proves nothing, because the material
measured is not the material the limits were set on. It is the one quality failure that leaves no
trace in the verdicts, because an expired control usually passes. This states the control results
entered after their material expired, with the lot, the expiry date, the days past expiry and the run
they came from.

The window is read on the day the result was entered, not the day the run started: the material is
expired when the control is measured, and a run that spans the expiry date is caught at the point it
matters.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report outage-clash --at DAY [--client CODE] [--out PATH]`

A due date is promised against a bench that works. `report instrument-downtime` says which instrument
is out and for how long, and `report overdue` says what is already late; neither says which promises
are already broken by an outage that has been booked, so the first anyone hears of it is the client
ringing. This states the open tests whose due date falls inside an outage of the instrument they need,
with the outage window, the days of it inside the promise and the days left before the due date.

An outage that opens before the report day is clipped to it, and one that has not ended runs to the
due date, because an instrument still in pieces is still not working. A test whose instrument has no
maintenance booked is not on the list, and a released or cancelled test is not a promise.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report hold-clash --at DAY [--client CODE] [--out PATH]`

Every method-analyte carries a hold time and every ordered test carries a due date, and the two are
set in different places with nothing comparing them. A test can therefore be promised for a day the
method cannot reach: the sample is out of hold before the bench is due to report it, and the number
that finally comes out is not defensible. This states those tests, with the hold deadline, the due
date and the gap in hours between them, the widest gap first.

Only open tests are read: a released or cancelled test has nothing left to decide about. The day is
the day the report is taken, and a test ordered after it is not yet open. The gap is the number to
argue with: an hour is a scheduling problem, a week is an order that should never have been taken.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report qc-chart --from DAY --to DAY [--material CODE] [--analyte CODE] [--out PATH]`

`report qc-loss` prices the runs that failed. This shows the drift that comes before the failure: a
method sitting one standard deviation above its mean for a month still passes its controls, and is
the one to look at before it starts failing. Each row is one control result with the value, the mean
and standard deviation that judged it, and how far the point sat from the mean in hundredths of a
standard deviation, flagged `warn` at two and `fail` at three.

The limits are the ones in force on the day the result was entered, not the ones in force now, so a
window that spans a change of limits does not re-judge the points taken before it. A limit with no
spread cannot be charted: the point comes back with no deviation rather than a division by zero. The
chart can be narrowed to one material, one analyte, or both.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report void-reasons --from DAY --to DAY [--out PATH]`

`report void-invoices` counts the invoices that were withdrawn; this says why. The reason is the
one the operator typed when the invoice was voided, read from the audit entry that recorded it,
grouped month by month with the value each reason cost and its share of the month.

A void recorded without a reason is kept as `unsaid` rather than dropped: a change nobody explained
is the one worth seeing.

Exit: `0`; `2` when the window ends before it starts.

### `report void-invoices --from DAY --to DAY [--out PATH]`

A void invoice is the billing side of an amended result: the client holds a document with a number
on it and the number is wrong. The receivable reports skip voids on purpose, because a void is not
money owed, which is why nothing else in the report set showed how often it happens.

Each row is a month of issue, and the share is measured on value rather than count (`void_bp`),
because one withdrawn month-end invoice matters more than a handful of small ones.

Exit: `0`; `2` when the window ends before it starts.

### `report ledger --client CODE --from DAY --to DAY [--out PATH]`

A statement summarises the window; a ledger is the window itself. Every invoice, credit note and
payment of the account is a row with its day, its document and what it did to the balance, and
the balance is the same figure the statement closes on.

The first row is the opening balance - what the account owed before the window - so the last row
is what it owes at the end. Within a day the documents come before the money: an invoice issued
and paid the same morning reads as a bill and then a payment, never the other way round.

Exit: `0`; `2` when the account is unknown, or a day is malformed or the window is reversed.

### `report movements --from DAY --to DAY [--client CODE] [--out PATH]`

The journal the money reports read from. Each bill, void, credit, allocation, receipt, reversal and
refund is one row on its own day. Charge changes what the client owes, applied moves a receipt to a
bill, and cash is what reached or left the bank.

Exit: `0`; `2` when a day is malformed or the window ends before it starts.

### `report tax-by-client --from DAY --to DAY [--client CODE] [--out PATH]`

A tax return is filed for the laboratory, but the questions asked of it are per client: who is
exempt, whose rate changed, and which account's tax makes up half a quarter. This reads the issued
invoices per account and quarter and states the taxable base, the tax and the rate that came out of
them.

The effective rate is computed from the money rather than read from the rate column, so an account
invoiced across a rate change shows what it actually paid. Drafts and voided invoices carry no tax
and are left out, and the largest tax of a quarter comes first.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report tax-month --from DAY --to DAY [--out PATH]`

A quarter's return is three months added together, and an office that cannot see the months cannot
tell a bad quarter from a bad filing. Each row is one month of issued invoices and the credit notes
issued inside it, both on their own dates, with the tax after the credits.

Exit: `0`; `2` when the window ends before it starts.

### `report tax-quarter --from DAY --to DAY [--out PATH]`

The tax a quarterly return is filed for, one row per quarter: invoices issued inside it, the
credits issued inside it, and the tax left after those credits. The months stay the record and
the quarter is the three months added, so a quarter can never disagree with its own months.

Exit: `0`; `2` when the window ends before it starts.

### `report quote-expiry --at DAY [--days N] [--out PATH]`

The quotes nobody answered that are about to close: still marked `sent`, validity inside the
horizon, oldest expiry first, with the days left and the value at stake. A quote that lapses today
is on the list with nothing left rather than falling between two readings.

`report quote-lapsed` is the other half - the quotes whose validity passed while they were still
marked as sent - which is the list `quote expire` is run from.

Exit: `0`; `2` when `--days` is negative.

### `report quote-funnel --from DAY --to DAY [--out PATH]`

Quotes are the only document that says what the office hoped to earn. Each row is one month of
issue: how many were sent, accepted, declined and expired, the value on the sent side and the
value on the accepted side, and the conversion rate in basis points. A draft was never sent, so
it is not in the funnel.

The month is the month of issue, not the month the answer came back: the question is what this
month's selling was worth, and a quote accepted a month later still came from that work.

Exit: `0`; `2` when the window ends before it starts.

### `report retention --at DAY [--days N] [--client CODE] [--out PATH]`

The disposal list. A sample is kept for a fixed period after it arrived - thirty days unless
`--days` says otherwise - and this is every sample received longer ago than that and not yet
disposed, oldest arrival first, with the day it became due. The clock starts at receipt, not
collection: what the laboratory is holding is what it received.

`report retention-summary` is the same list counted per matrix, largest pile first, with the
oldest sample in each pile, because the store is emptied a shelf at a time.

Exit: `0`; `2` when `--days` is negative.

### `report zero-rated --from DAY --to DAY [--client CODE] [--out PATH]`

A zero-rated invoice is legitimate - an exempt supply, an export, a client the law names - and it is
also the easiest place for a rate to be wrong: a client set to no tax by mistake looks exactly like
one that should be, and the return is short by whatever they were billed. This states, per account,
what was billed with no tax, what was billed with tax and the zero-rated share in basis points.

An account that is entirely zero-rated stands at a thousand basis points, which is the row to check,
and the largest exposure comes first. Drafts and voided invoices are not supplies and are left out.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report vat --from DAY --to DAY [--out PATH]`

The VAT return for a period, one row per tax rate: invoices issued inside it, their
net and tax, the credit notes issued inside it, and the net and tax those credits
reverse. A credit note is split back into net and tax with the exact inverse of the
rate the invoice was built with, so the two parts always add up to the gross amount.
Drafts were never issued and voided invoices were never owed, so neither appears.

The closing line prints the taxable base and the tax the laboratory owes for the
period, in cents. `--out` writes the per-rate table as a delimited file.

Exit: `0`; `2` when the period ends before it starts or a day is malformed.

### `report deposit-slip --on DAY --method METHOD [--out PATH]`

One day's receipts by one route, as the slip the bank asks for: every payment that went into the
envelope with its reference, the client and the amount, and the total the clerk writes on the
top. Cash and a transfer do not go in the same envelope, so the route is one method rather than
all of them.

A reversed payment is not money and is not on the slip. `--out` writes the items as a delimited
file; the day and the total are printed either way.

Exit: `0`; `2` when the day or the method is malformed.

### `report unapplied-age --at DAY [--client CODE] [--out PATH]`

Money that arrived and no invoice has claimed, with the one figure that makes the list
actionable: how many days each payment has been waiting. Oldest first, so the payment that has
been sitting longest is the first row.

The age is counted from the day the money arrived to the report day, in whole days, so a payment
received that morning is zero days old. A payment received after the report day is not counted: a
month-end reading has to stay what it was on the day.

Exit: `0`; `2` when the day is malformed or the client is unknown.

### `payment transfer PAYMENT_ID --to-client CODE --reason TEXT`

Money arrives under the wrong account often enough that correcting it by hand is how a ledger
drifts from the bank: the payment is deleted and re-recorded, its reference changes, and the
history goes with it. The transfer keeps the row, the reference, the date and the amount, and
changes only the client, so the receipt the client already has still matches the ledger.

Refused: a reversed payment, a payment with any live allocation (the money is somebody's
settlement - unapply it first, which is a decision with its own record), a payment that has been
partly refunded, and a transfer to the client it already belongs to.

Exit: `0`; `2` when the payment or the client code is unknown or the transfer is refused.

### `report credit-pace --from DAY --to DAY [--out PATH]`

A credit note is money given back: a re-run, a rejected sample, an early-settlement discount, a
pricing mistake. One a month is a business and five a week is a bench with a problem, and counting
them month by month hides it because the work grows too. Each row is a month with the notes issued,
what they came to, what the same month gave back a year earlier, the difference and the change in
basis points.

A month that gave back nothing a year ago has no change rather than a full one, because there is no
figure to be a percentage of.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report credit-note-age --from DAY --to DAY [--client CODE] [--out PATH]`

A credit note is the office admitting something was wrong, and the number that matters is not how
many there were but how long they took: a note issued the day after the invoice is a typo caught in
time, and one issued two months later is a client who has already paid the wrong amount. This states,
per account, the notes issued in the window, the mean days from the invoice to the note and the worst
one, the slowest account first.

The clock starts at the invoice the note corrects, even when the note corrects a service from an
earlier month, because the client's clock started when the document arrived.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report credit-reasons --from DAY --to DAY [--out PATH]`

A credit note list answers what was credited; it does not answer why, and the why is what can be
acted on - a month of goodwill credits is a service problem, a month of price corrections is a
quoting problem. Each row is a month and a reason: the notes issued, what they came to and that
reason's share of everything credited in the window.

A reason is whatever was typed when the note was issued, so the same sentence typed two ways is two
rows: the report shows the reasons as recorded rather than guessing at categories.

Exit: `0`; `2` when the window ends before it starts.

### `report credit-method --from DAY --to DAY [--out PATH]`

`report credit-reasons` groups the credit notes by the words on them and `report rework-methods`
counts the tests that went back on the worklist; neither says which method's work was credited, and
that is the number a quality review acts on. A method that keeps coming back is a method whose
result was wrong, not a client who changed their mind.

Each row is a method with the credit notes issued in the window that named a line of its work, what
they came to, and the method's share of the window's credits in basis points. A credit that names no
line, written off the whole invoice, cannot be attributed to a method: it is stated in its own
`(no line)` row rather than spread over the methods that did nothing wrong. The method that took the
most back comes first.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report credit-share --from DAY --to DAY [--client CODE] [--out PATH]`

A credit note is the only way money leaves an invoice after it was raised: a correction, a discount,
a re-test the laboratory agreed to pay for. This states, per account and quarter, what was invoiced,
how many notes were issued and what share of the billing came back in basis points, the worst share
of each quarter first.

A note is counted in the quarter it was issued in, even when the invoice it corrects was raised
earlier, and an account credited in a quarter it was not billed in still appears with a base of zero.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report credit-usage --at DAY [--out PATH]`

Each client's credit limit against what it owes on the day asked about: the limit, the
outstanding balance, how much of the limit that is in basis points, and whether the account is
clear, near it (eighty percent or more) or over. A client with no limit set says so rather than
being measured against zero; a limit of zero is over the moment anything is owed.

Only open invoices count: a paid invoice is money that arrived, and a draft was never sent.

### `report collection-rate --from DAY --to DAY [--client CODE] [--out PATH]`

The revenue report says what was invoiced and the cash-flow report says what arrived; neither ties
the money that arrived to the invoices that asked for it, so a quarter can look healthy while its own
invoices sit unpaid. This states, per account and quarter, what was invoiced, what was collected
against those invoices and the collected share in basis points.

Allocations count only when the payment stayed: a reversed payment collected nothing, and an
allocation taken back is not money. A client who has paid part of an invoice shows the part, which is
the honest reading of a quarter still running.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report credit-cover --at DAY [--days N] [--client CODE] [--out PATH]`

Credit on the books is money already received and not yet claimed by an invoice, and the question
after "how much" is "how far does it go". This measures each client's credit against their own
billing over a trailing window ending on the day of the report: a thousand pounds is a rounding
error for a client billing twenty thousand a quarter and a small fortune for one who has stopped
sending work.

The cover is in whole days and is left blank for a client with credit and no billing in the window,
because there is nothing to divide by and zero would read as "the money is spent".

Exit: `0`; `2` when the day is not a date, the window is not a positive number of days, or the
client code is unknown.

### `report credit-age --at DAY [--client CODE] [--out PATH]`

Credit is only a problem once it is old: a transfer from last week is money in flight, the same
transfer from last year is either a client who overpaid and forgot or an account that will ask for
it back. Every unapplied payment is bucketed by the days between the day it arrived and the day
asked about, so the office can see how much of the credit is fresh and how much needs a letter.

Reversed payments are not credit and refunded money has gone back out, so neither is counted - the
total is the figure `report client-credit` sums per client.

Exit: `0`.

### `report client-balance --at DAY [--client CODE] [--out PATH]`

The office answers "where does this account stand" four times, in four reports: revenue, credits,
receipts and unapplied money. This is the same four on one line per client, on one day.

Each row carries what was invoiced, credited, received, still owed and sitting unapplied, with the
settled share in basis points, the largest balance first. Every figure is read on `--at`, so a
month-end reading stays what it was on the day, and the outstanding is the invoice balances that
`report aging` buckets. The footer adds the book's owed and unapplied totals so the table can be
tied to the ledger.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report price-gap --at DAY [--client CODE] [--out PATH]`

A negotiated price is the largest discount the laboratory gives, and the one nobody revisits: the
catalog rises, the client's list does not, and the gap widens quietly. This reads the price list in
force on `--at` against the catalog price of the same method-analyte pair, per client.

Each row carries the list's catalog value, its negotiated value, the gap in basis points, how many
lines are priced under the catalog, the day the price started and how many days it has stood. The
gap is weighted by catalog value, not by line count, so a discount on an expensive method is not
hidden behind a cheap one, and the widest gap comes first.

Exit: `0`; `2` when the day is not a date or the client code is unknown.

### `report client-credit --at DAY [--out PATH]`

The other side of the receivables report: cash that arrived and no invoice has claimed. A client
with 20,000 owed and 5,000 sitting unapplied does not owe 20,000 in any conversation the office is
about to have. Only money received on or before the day counts, so the report can be read for a
past day, and a payment that has been refunded or reversed is not credit.

### `payment unapplied [--client CODE] [--min-days N] [--out PATH]`

Money that arrived and no invoice has claimed, oldest first, with the total still unapplied. It is
a client's credit, not revenue, and it is the figure that makes a statement and a set of invoice
balances disagree.

`--min-days` leaves this morning's receipts out of the conversation and keeps the money that has
been sitting long enough to ask about; `--out` writes the same columns to a delimited file.

Exit: `0`; `2` when the client is unknown.

### `payment unapplied [--client CODE]`

`payment list [--client CODE] [--from DAY] [--to DAY] [--out PATH]` prints the payments received,
newest first, with what each allocated and what no invoice has claimed. `--from` and `--to` narrow
it to the money that arrived in a window - both days included, read on the day the money arrived
rather than the day it was entered - and `--out` writes the list to a delimited file.

Lists the payments that still have money no invoice has claimed, oldest first, with the
amount received, the amount applied and the rest. This is the figure the office works from
at month end: cash in the bank that the ledger still owes a client against, and the one
number that makes a statement and a set of invoice balances disagree.

A fully applied payment is not listed, and a reversed one is not money.

Exit: `0`; `2` for an unknown client code.

### `payment apply-oldest ID`

Applies one payment to the client's open invoices, oldest due date first, filling each one
up to its balance until the payment runs out. It is the allocation rule applied repeatedly,
so an invoice never takes more than it owes and the payment never covers more than it is;
what is left stays unapplied as the client's credit.

Two refusals: a payment that is already fully applied, and a client with no open invoice -
a payment with nowhere to go has to be known to have stayed unapplied, not silently dropped.

Exit: `0`; `2` for an unknown or reversed payment, a fully applied payment, or a client
with nothing open.

### `payment receipt ID`

Shows one payment as a receipt: the client, the day it arrived, the method, the amount,
the invoices it was applied to with the amount applied to each, and the part of it that no
invoice has claimed yet. The applied amounts add up to the payment's `allocated_cents` and
the rest is the client's credit sitting in the bank account.

Exit: `0`; `2` for an unknown payment identifier.

### `instrument windows --code CODE`

Lists the maintenance windows recorded for one instrument, oldest first, with the day it
started, the day it came back (empty while it is still out), the reason, the cost in cents
and the vendor.

Exit: `0`; `2` for an unknown instrument code.

### `report receipts-pace --from DAY --to DAY [--out PATH]`

A month's receipts on their own say nothing: the same figure is growth in a quiet year and a collapse
in a busy one. The work is seasonal, so this reads each month in the window against the same month a
year earlier: what was received, what that month brought last year, the difference and the change in
basis points.

A month with nothing received a year ago has no change rather than a full one, because there is no
figure to be a percentage of.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report receipts-month --from DAY --to DAY [--out PATH]`

`report receipts` gives the window total by method, which is what a bank reconciliation is done
against. This splits the same money by month, which is what shows the mix changing: a laboratory
moving from bank transfer to card sees it here first, and so does one whose acquirer started
holding settlements over a weekend.

Each row is a month and a method, with the payments, the money, and the method's share of its
month in basis points. A reversed payment is not money and is left out of both reports.

Exit: `0`; `2` when the window ends before it starts.

### `report card-share-pace --from DAY --to DAY [--out PATH]`

A card receipt costs a fee and a transfer costs nothing, so the share of the money arriving by card is
a running cost on every settled invoice. `report receipts-month` says what that share was in a month;
it does not say whether it is drifting, and the drift is what the acquirer's yearly rate is negotiated
on. This reads each month against the same month a year earlier, with the money received, the card
part, the share in basis points and the change from last year.

Reversed payments are left out, as in the receipts reports: they are not money that arrived. A month
with no receipts a year ago has no change rather than a full one. A month with no receipts at all has
no row, because there is no share to state.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report receipt-lag --from DAY --to DAY [--out PATH]`

The turnaround report measures the laboratory's own work, from arrival to result. What happens
before arrival is the site's or the courier's work, and it lands on the laboratory's due dates all
the same.

Each row is a month of receipt and a client: the samples received, the mean and worst days between
collection and receipt, and how many took longer than three days. A sample collected and received
the same day counts as zero days, which is the honest reading of a courier who did the job.

Exit: `0`; `2` when the window ends before it starts.

### `report receipts --from DAY --to DAY [--out PATH]`

Money received in a window, grouped by how it arrived: one row per method with the number of
payments and the total. These are the figures that should match the bank statement, the card
acquirer's report and the till, which is what a reconciliation starts from.

A reversed payment is not money and is left out; both ends of the window are included, so a
payment on the last day of the month belongs to that month.

Exit: `0`; `2` when the window ends before it starts or a day is malformed.

### `client contact-add CODE --name NAME [--role ROLE] [--email EMAIL] [--phone PHONE] [--primary]`

An account carries one billing email and one phone, which is the right address for an invoice and
the wrong one for the call that has to happen today: a sample arrived unsealed, a result needs a
decision, a pickup has to be moved. Contacts are those names, kept beside the account instead of
in whoever's inbox.

A client may hold several contacts and at most one of them is primary. The first contact added
becomes primary, because a list with nobody at the top is a list nobody uses. A name the account
already carries is refused rather than duplicated.

Exit: `0`; `1` when the client is unknown, the name is blank or already on file.

### `client contact-list CODE`

Every contact of one account, the one to ring first at the top and then by name. An account with
no contacts answers with nothing rather than an error: having no names yet is a state, not a fault.

### `client contact-primary CODE --name NAME`

Move the first-call mark. The contact that held it loses it in the same transaction, so an account
never ends up with two names at the top.

### `client contact-remove CODE --name NAME`

Remove one contact. The account keeps the rest, and losing the primary leaves no primary rather
than promoting somebody nobody chose.

### `client terms CODE --days N [--redate]`

Changes the client's payment terms, which is what the next invoice's due date is counted from.
`--redate` also moves the due date of every invoice of that client that is still open - issued or
part paid - to its own issue date plus the new terms, because an office that agrees new terms
usually means the invoices already out as well. Each invoice it moved is audited with both dates.

A draft has not promised anything yet and a settled invoice has nothing left to be due, so both
are left alone; an invoice already on the new terms is not rewritten.

Exit: `0`; `1` when the account is closed; `2` when the account is unknown, the terms are out of
range or the code is malformed.

### `client credit-check CODE --amount AMOUNT [--at DAY]`

Asks the question the issue refusal answers, before anything is drafted: an invoice of this size
against what is left under the account's ceiling. It reads the same exposure `invoice issue`
compares, on the day given (`--at`, defaulting to the database's own day), so the answer here and
the refusal there cannot disagree.

An account with no ceiling reads as unlimited rather than zero. The verdict is `passes`, `over
the ceiling by N cents`, or `no ceiling`, and the JSON carries the limit, the exposure, the
headroom and the amount.

Exit: `0` - this is a question, not a change; `2` when the account is unknown, the amount is
malformed or the day is malformed.

### `client credit-limit CODE --amount AMOUNT [--clear]`

Puts a ceiling on what an account may owe. It is checked when an invoice is issued: `invoice
issue` is refused when the account's exposure - what its invoices still ask for on the issue
date, less the money the ledger already holds - plus this invoice would go past the limit. An
account that has paid ahead is therefore not stopped over money it has already handed over.

Zero is a real ceiling and stops the next invoice; `--clear` removes the ceiling altogether.
The change is audited with the value on both sides.

Exit: `0`; `1` when the invoice would go past the ceiling; `2` when the account is unknown, the
amount is malformed, or neither `--amount` nor `--clear` is given.

### `payment refund ID --amount AMOUNT --method METHOD --refunded-on DAY --reason TEXT`

Sends part of a payment back to the client. A refund is money leaving the account, not a
correction: the payment did arrive and the invoice it paid stays paid, so a refund can only
come out of what is still unapplied. Money an invoice has claimed belongs to that invoice, and
a reversed payment never stayed at all, so both are refused rather than leaving a statement
that no longer adds up.

Exit: `0`; `1` when the amount is larger than what is left of the payment, or the payment is
reversed; `2` when the day is malformed or in the future, or the payment is unknown.

### `payment apply-credit --client CODE --invoice INVOICE_ID [--amount AMOUNT]`

The case this exists for: a client pays in advance, or pays without saying which invoice, and the
credit sits on the account until somebody decides where it goes. Picking the payments one at a
time by hand is how the oldest transfer is forgotten and the newest used, so the money is taken
oldest first and the invoice takes only what it owes.

`--amount` narrows it to part of the balance; without it the whole balance is settled as far as
the credit reaches, and the uncovered remainder is printed.

Refused: an invoice that owes nothing, an invoice belonging to another client, an amount above the
balance, and a client with nothing unapplied - the office has to know the credit was not there.

Exit: `0`; `2` when the client or the invoice is unknown or the application is refused.

### `payment apply-all --on DAY [--client CODE]`

The month-end job in one command: every payment received on that day that no invoice has claimed
is applied to the client's oldest open invoices, in due-date order, until it runs out. Money that
arrived on another day is left alone, and each payment is its own transaction, so one refusal
does not undo the ones already applied.

A payment with nothing open to pay keeps the money as the client's credit and says so in its row
rather than stopping the run: the office still has to decide what that credit is for.

Exit: `0`; `2` when the day is malformed or the client is unknown.

### `payment split PAYMENT_ID --line INVOICE_ID:AMOUNT [--line ...]`

One transfer often settles three invoices, and entering that as three commands leaves a
half-applied payment behind when the third is refused. Each `--line` gives an invoice and its
share; they are applied in the order given, inside one transaction, so either the whole transfer
lands or none of it does.

Each share is the allocation rule itself - never more than the invoice owes, never more than the
payment has left - and a refusal names the invoice that could not take its share.

Exit: `0`; `1` when a share is larger than its invoice or the shares are larger than the payment;
`2` when a line is malformed, the payment is unknown, or no line is given.

### `payment unapply PAYMENT_ID --invoice ID --reason TEXT`

Money applied to the wrong invoice is the commonest mistake in a ledger, and deleting the
allocation would erase the fact that it happened. The row stays and is marked instead, with the
reason, and every sum over allocations reads only the live ones: the invoice's paid total and
status are recomputed from what remains, the payment holds the money again, and the reports that
count what is owed stop counting the reversal.

A payment applied to the same invoice more than once is refused rather than guessed at - which
allocation to undo is a decision the command cannot make for the office. The refusal lists them,
and `--allocation ID` names the one to undo.

Exit: `0`; `1` when there is no live allocation to that invoice, or there is more than one;
`2` when a day, an identifier or the reason is malformed, or the invoice or payment is unknown.

### `payment reconcile-all --on DAY [--line METHOD:AMOUNT ...] [--tolerate AMOUNT] [--out PATH]`

The month-end version of `payment reconcile`: the bank statement is one page of lines, one per
route, and reading them a command at a time is how a route gets skipped. Every route the ledger
knows about is listed with what it recorded; a route the statement mentions is compared, and the
gap is printed beside it. A route the statement does not mention cannot fail the day, because
nothing was claimed about it.

Exit: `0` when every compared line is inside the tolerance; `1` when one is not, with the total
difference printed.

### `payment credit-refund --client CODE --amount AMOUNT --method METHOD --on DAY --reason TEXT`

The client overpaid, or paid for work that was cancelled, and asks for it back. Which payment it
comes out of is not a decision to make one at a time: the oldest money is the money that has been
sitting there longest, so that is what goes back, and the rest comes from the next oldest until the
amount is covered.

Refused: a refund larger than the credit (the office has to know it is being asked for money that is
not there), and money an invoice has claimed - that is not credit, and refunding it would leave the
invoice settled by cash that has gone back out.

Exit: `0`; `2` when the client is unknown or the refund is refused.

### `payment reconcile --on DAY --method METHOD --total AMOUNT [--tolerate AMOUNT] [--out PATH]`

One day, one route: what the statement says arrived, what the ledger says, and the gap between
them. The ledger side is the same set the deposit slip carries - every payment received that day
by that route, reversed ones excluded - so the reconciliation and the trip to the bank are
looking at the same money.

`--tolerate` is the gap the office is willing to call a match, and it defaults to zero: a bank fee
on an incoming transfer is normal, and a report that refuses to close on one is a report nobody
uses. The command exits `1` when the gap is wider than the tolerance, which is what a script
needs, and prints both figures and the payments behind the ledger side either way.

Exit: `0` when the day closes; `1` when it does not; `2` when the day, the amount or the method
is malformed.

### `payment refunds ID`

Every refund paid out of one payment, oldest first, with the day it left, the route and the
reason, and the total at the end. It is the list the client's statement and the bank account
have to agree on.

Exit: `0`; `2` when the payment is unknown.

### `report dso-pace --from DAY --to DAY [--client CODE] [--out PATH]`

Days sales outstanding is a number without a direction: eleven days is good news for a client who used
to take thirty and bad news for one who used to take seven. Each row is an account with the invoices
that settled in the window, the mean days they took, the same figures for the same window a year
earlier, and the change in days - the accounts that slowed down first.

The comparison is the same window a year earlier rather than the quarter before, because the work and
the money are both seasonal. A client with no settlements a year ago has no change, and only cash
settles an invoice: a credit note or a write-off did not take a payment.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report dso-over-terms --from DAY --to DAY [--client CODE] [--out PATH]`

Days sales outstanding says how long a client took; it does not say whether that was late. A client on
thirty-day terms paying in thirty-five and one on sixty-day terms paying in fifty-five have the same
figure and opposite meanings. This states, per account, the terms it works to, the invoices cash
settled in the window, the mean days past those terms and the worst one, the latest payer first.

A negative mean is an account that pays early. Only cash settles an invoice: one cleared by a credit
note or written off took no payment, and a reversed payment did not stay.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report dso-month --from DAY --to DAY [--client CODE] [--out PATH]`

One month's days-to-pay is a number; twelve of them are a story about whether the office's chasing
works. Invoices are grouped by the month the last payment arrived - when the money was collected -
and each month carries its own mean and its own worst invoice.

The rules are `report dso`'s: only cash settles an invoice, a credit note or a write-off did not take
a payment, and a reversed payment did not stay.

Exit: `0`.

### `report dso --from DAY --to DAY [--client CODE] [--out PATH]`

How long each account took to pay, for the invoices cash settled inside the window: the days
from the issue date to the day the last payment for that invoice arrived. One row per client
with the number settled, the mean days and the worst invoice named, because an average hides
the one account that is the reason the figure is high. The slowest client is first.

Only cash settles an invoice here. One cleared by a credit note or written off did not take a
payment, and a reversed payment did not stay, so none of the three counts. The window is read
on the settlement day, so an invoice issued in March and paid in April belongs to April.

Exit: `0`; `2` when the window ends before it starts, a day is malformed, or the client is
unknown.

### `report exposure --at DAY [--out PATH]`

Two figures sit on opposite sides of the same account, and this report puts them on one line
per client: what the invoices still ask for on the day, and the money that arrived and no
invoice has claimed. The difference is the exposure - what the account still costs if it never
pays another penny - and it is floored at zero, because a client in credit owes nothing.

A client that only holds credit is listed with nothing outstanding: the credit is the reason
the account is quiet, and leaving it out would hide it. Money received after the report day is
not counted, so a month-end reading stays what it was on that day.

Exit: `0`; `2` when the day is malformed.

### `report application-lag --from DAY --to DAY [--client CODE] [--out PATH]`

A payment that arrived and has not been applied is money the office cannot see: the client has paid,
the invoice still reads overdue, and the reminder run posts a letter to a client who already settled.
This states, per account, the payments received in the window, how many were applied, the mean days
from arrival to first allocation and the worst one, the slowest account first.

A payment nobody has applied is counted as received but not in the mean, because it has no end yet.
A reversed payment is not money that arrived and is left out.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report audit-money --from DAY --to DAY [--actor NAME] [--out PATH]`

Every money change recorded inside the window, oldest first, with the day, the person, the action
and the amount the entry itself carries: what a payment was worth, what an allocation applied,
what a write-off cleared. An action that carries no single amount - issuing an invoice, voiding
one - shows none rather than a figure the report made up.

The audit log is the only place where "who changed what, and when" has one answer for invoices,
payments, credits and refunds together, which is why this reads it rather than asking each table
about its own history. `--actor` narrows it to one person, which is the question asked when a
figure looks wrong.

Exit: `0`; `2` when the window ends before it starts or a day is malformed.

### `report writeoff-candidates --at DAY [--min-days N] [--client CODE] [--out PATH]`

A write-off is a decision, and this is the list that precedes it: the invoices still owed, how
long they are overdue, the balance and the last time anyone asked about them, ordered by the
amount rather than the age because the decision is taken on money.

`--min-days` is the line the office draws - 90 days by default - and an invoice younger than that
is not a candidate however much it is worth. The balance is the same figure `report aging`
buckets, so a candidate list and the aging cannot disagree.

Exit: `0`; `2` when the day is malformed, `--min-days` is negative, or the client is unknown.

### `report late-fees --from DAY --to DAY [--client CODE] [--out PATH]`

Every late fee charged inside the window, with the fee's own invoice, the invoice it was charged
for, the days late, the annual rate and the amount. The record is the audit entry the charge
left, which is the list a client's query is answered from and the figure the office reads when it
asks whether charging interest is worth the argument.

Exit: `0`; `2` when the window ends before it starts, a day is malformed, or the client is
unknown.

### `report writeoff-reasons --from DAY --to DAY [--client CODE] [--out PATH]`

The write-off report lists invoices one by one, which is what an accountant reconciles against and
not what a manager acts on: four debts gone for one reason in a month is a credit-control problem,
and four for four reasons is four decisions. This groups the write-offs of a window by month and
reason, with the count and the money of each, the costliest reason of the month first.

A write-off is dated by the credit note that cleared the debt rather than by the day the entry was
made, and one with no reason recorded is grouped under its own name rather than dropped.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report writeoff-pace --from DAY --to DAY [--client CODE] [--out PATH]`

A write-off is the end of a debt: billed, chased, given up on. A quarter with two is a business and a
quarter with twenty is a credit control problem, and counting them month by month hides it because
the work grows too. Each row is a month with the invoices written off, what they came to, what the
same month cost a year earlier, the difference and the change in basis points.

The amount is the balance each write-off cleared, read from the audit entry that recorded it, so a
debt credited in two steps is not reported as the whole invoice. A month that wrote nothing off a
year ago has no change rather than a full one.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report writeoff-share --from DAY --to DAY [--client CODE] [--out PATH]`

A write-off of 4,000 is a different fact on an account billed 40,000 and on one billed 400,000, and
the write-off report lists the amounts without the base they sit on. This reads the money written off
in a window against the money invoiced to the same account in the same window and states the share in
basis points, the worst account first.

The write-off side is dated by the credit note that cleared the debt rather than by the day the entry
was made, so a debt written off on the last day of a quarter stays in that quarter. An account that
was written off but billed nothing inside the window still appears, with a base of zero.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report writeoffs --from DAY --to DAY [--client CODE] [--out PATH]`

Invoices written off inside the window, oldest first, with the client, who made the decision, the
reason the credit note carries and the balance the write-off cleared. The amount comes from the
audit entry the write-off left rather than from the invoice total, so a debt credited in two
steps is reported as what was actually given up.

A plain credit note is not a write-off and does not appear here: crediting part of an invoice is
a correction, and writing off the rest is giving up. The two are counted apart on purpose.

Exit: `0`; `2` when the window ends before it starts, a day is malformed, or the client is
unknown.

### `report refund-share --from DAY --to DAY [--client CODE] [--out PATH]`

A refund is the only way cash leaves after it arrived, and it is the figure an owner asks about first:
a client who pays and is refunded every month is not a client, and a month with refunds far above its
own history is a month where something was charged wrong. This reads each month's refunds against the
money received in the same month and states the share in basis points, the worst share first.

Receipts are grouped by the day they were received and refunds by the day they were refunded, so both
sides describe the same month of cash. A reversed payment is not received money, and a refund with no
receipts in the window still appears with a base of zero.

Exit: `0`; `2` when a day is not a date, the window runs backwards, or the client code is unknown.

### `report refunds --from DAY --to DAY [--client CODE] [--out PATH]`

Every refund paid out inside the window, oldest first, with the client, the payment it came out
of, the route it left by, the amount and the reason. It is the other half of `report receipts`:
the bank statement shows the outflow, and this says which client and which payment it was.

The window is read on the day the money left, not the day the payment arrived, and both ends
are included. `--client` narrows it to one account, and an account that does not exist is a
refusal rather than an empty list.

Exit: `0`; `2` when the window ends before it starts, a day is malformed, or the client is
unknown.

### `report credits --from DAY --to DAY [--client CODE] [--out PATH]`

Every credit note issued inside the window, oldest first, with the client, the invoice it
reversed, the reason and the amount. A credit note is money leaving without cash moving, so
the window view is what an accountant reads: how much was given back last quarter, and
whether it was the same reason every time.

A credit against a cancelled invoice is left out: it reversed a charge nobody owed, which is
not money the laboratory gave back. The closing line prints the total credited.

Exit: `0`; `2` for an unknown client code, a reversed window or a malformed day.

### `report forecast --at DAY [--within N] [--out PATH]`

The open invoices, bucketed by the week their due date falls in, from the report day. The first
row is the money already late - expected now rather than in a week - then seven-day windows, and
anything due past the horizon lands in a `beyond` row with its total, so the buckets always add
up to what the invoices owe. Empty buckets are left out.

The amount is what each invoice still owes on the report day, the same rule `report aging` and
`report receivables` use. It is what would arrive if every client paid on the day the invoice
says, which is the number a plan is written on, not a promise.

Exit: `0`; `2` when the day is malformed or `--within` is less than one day.

### `report collections --from DAY --to DAY [--client CODE] [--out PATH]`

Invoiced against collected per month, with the share of the bill that has come in. It is not the
cash-flow report: a client pays March's invoice in April, so the rate is read on the month the
bill was issued and the money is counted in the month it arrived.

The rate is collected over invoiced in basis points, and a month that billed nothing has no rate
rather than a perfect one. A reversed payment was never collected and does not count.

Exit: `0`; `2` when the window ends before it starts, a day is malformed, or the client is
unknown.

### `report cashbook --from DAY --to DAY [--out PATH]`

One line per day that moved money: the receipts with their count, the refunds with theirs, the
day's net and the running figure from the window's first day. It is the page read before a bank
run, where the cash-flow report is read at month end.

A reversed payment is not money and is left out; a refund comes off the day it left, not the day
the payment arrived; days with nothing on them are not listed. The running figure starts at zero
on the first day of the window - it is not the bank balance, because the account had money in it
before the window opened and Specima holds no opening balance.

Exit: `0`; `2` when the window ends before it starts or a day is malformed.

### `report cashflow --from DAY --to DAY [--out PATH]`

Invoiced, credited and received per month, oldest month first, from the documents by their
own dates - the same rule the statement and the tax return use, so the three cannot
disagree about which month a document belongs to. The last column is what the month did to
the bank balance: what arrived less what was credited back. It is not profit: the cost of
the work is not in this database.

A voided invoice and a reversed payment are not money and are left out; a month with no
movement is left out rather than printed as a row of zeroes.

Exit: `0`; `2` when the window ends before it starts or a day is malformed.

### `report maintenance --from DAY --to DAY [--out PATH]`

What keeping the instruments working cost in a period, one row per instrument: the number
of maintenance windows, how many are still open, the days out of service and the total
cost in cents, ordered by cost. A window belongs to the period it started in, which is how
a service company invoices; a window still open counts its days to today, because the
instrument is out of service now and the figure should say so.

The closing line prints the total cost of the period. `--out` writes the table as a
delimited file for the budget review.

Exit: `0`; `2` when the period ends before it starts or a day is malformed.

### `instrument maintenance --code CODE --reason TEXT [--started-on DAY] [--cost AMOUNT] [--vendor TEXT]`

Takes an instrument out of service and records the maintenance window: the day it started
(default today, never in the future), what the work costs in money and who did it. One
instrument has at most one open window, because an instrument cannot be out of service
twice over. The cost is kept so the upkeep of an instrument can be read beside the work it
did.

Exit: `0`; `2` for an unknown instrument, a start day in the future, an instrument already
under maintenance, or a negative cost.

### `instrument service --code CODE [--ended-on DAY]`

Puts a maintained instrument back into service and closes its window on that day (default
today). The end day cannot be before the start day.

Exit: `0`; `2` for an instrument that is not under maintenance, or an end day before the
start.

### `invoice reissue INVOICE_ID --on DAY`

A voided invoice is a document the client was told to ignore, and the work it covered still needs a
document. This raises the replacement: the same lines in the same positions, at the same quantities
and prices, with a fresh number from the sequence and a due date that keeps the
original length of terms, counted from `--on`. The original tax rate stays, and `--on` cannot be
before the day the invoice was voided.

Only a voided invoice is reissued. An open or paid one is corrected with `invoice correct` or a
credit note, and the refusal names the steps. The replacement is drafted and then issued, which means it passes the
account's credit ceiling the same way every other invoice does.

Exit: `0`; `2` when the invoice is unknown, is not voided, or has no lines.

### `invoice write-off-all --client CODE --reason TEXT --issued-on DAY [--dry-run]`

An account that goes under is written off as a set, not one invoice at a time: the reason is the
same for all of them, and a run that stopped halfway would leave a debt nobody is chasing still
counting in the receivables. Every open invoice of the account gets its own numbered credit note,
and the invoices it cleared read as settled by the balance rule.

`--dry-run` shows what would be cleared without writing anything, because the figure is usually
needed before the decision rather than after. Each invoice is its own transaction, so one refusal
does not undo the ones already written, and the row says which one refused and why.

Exit: `0`; `2` when the account is unknown, a day is malformed, or the day is in the future.

### `invoice plan INVOICE_ID --agreed-on DAY --first-on DAY --count N [--every-days N] [--note TEXT]`

A client who cannot settle an invoice on its due date is often not a bad debt, it is an
arrangement. The plan records the arrangement: how many installments, the first day, and the step
between them. It divides what the invoice still owes on the day it was agreed, so a part payment
made first is not paid twice, and the remainder sits on the last installment so the schedule adds
up to exactly the amount it divided.

Refused: an invoice that owes nothing, a draft or void invoice, a plan agreed in the future, a
first installment before the day it was agreed, and a second plan on an invoice that already has
one. `--out` writes the schedule as a delimited file.

Exit: `0`; `2` when the invoice is unknown or the arrangement is refused.

### `invoice plans --at DAY [--client CODE] [--out PATH]`

The sheet the office checks a client's word against: which invoices are on a schedule, when the
next payment was promised, how many installments have fallen due, and what the invoice still owes
today. An invoice whose installments have all passed shows no next day - that is the row that
needs a conversation rather than a reminder.

### `invoice plan-change INVOICE_ID --agreed-on DAY --first-on DAY --count N [--every-days N] --reason TEXT [--note TEXT]`

A client who misses the first schedule usually gets a second one, and doing that by hand means
releasing the old plan and agreeing the new one in two commands, with a window in between where the
invoice is on no plan at all and a chase run could pick it up.

The release and the agreement happen together: the old row is ended with the reason and the new one
divides what the invoice owes now. The old plan is not deleted - it is the record of an arrangement
that was replaced, and its reason is why.

Exit: `0`; `2` when the invoice is unknown, is on no plan, or the new arrangement is refused.

### `invoice plan-record INVOICE_ID --installment N --on DAY --method METHOD [--reference TEXT]`

The office takes the call, hears "the second one went through", and has to write two rows: the
payment that arrived and the allocation that claims it. Done by hand, an installment gets recorded
as received and left unapplied, and the schedule reads behind while the bank is ahead.

The amount is the installment's own, so the money and the promise cannot disagree. `--reference`
defaults to the invoice number and the installment, which is what the client quotes back.

Refused: an invoice on no plan, an installment that is not on the schedule, and an invoice that
owes less than that installment.

Exit: `0`; `2` when the invoice is unknown or the recording is refused.

### `invoice plan-release INVOICE_ID --on DAY --reason TEXT`

Ends a plan: the invoice leaves the schedule and is chased again. The row keeps the day and the
reason, because taking a client off a schedule is a decision somebody may have to explain.

### `invoice remind-all --on DAY --channel C [--client CODE] [--min-days N] [--note TEXT] [--out PATH]`

Runs the day's chase in one pass: every invoice that is overdue by at least `--min-days` (1 by
default) and still owes money gets one reminder recorded on that day, by that route. The run is
safe to repeat - an invoice already reminded on the same day is skipped - and every skipped row
says why: too soon, nothing owed, or already asked today.

A reminder is a record, not a message: it says the office asked, when and how, which is what
`report chase` reads to show who has been chased and how often.

Exit: `0`; `2` when the day is malformed or in the future, the client is unknown, or the channel
is not one of the known routes.

### `invoice bill-all --period START..END --issue-date DATE [--draft-only] [--dry-run] [--out PATH]`

Runs the month's billing for every account in one pass, so no account is missed. An account on
hold or closed since is billed for its released work too, and its row says so. Three
rules keep it honest: an account with nothing released in the period is skipped with the reason
in its row rather than given an empty invoice; an account whose credit ceiling the invoice would
pass keeps its draft, with the refusal in the row, and the run carries on; and each account is
its own transaction, so one refusal does not undo the invoices already written.

`--draft-only` writes the invoices without issuing them. `--dry-run` writes nothing at all and
reads the same draft the build does, so what it shows is what the run would write.

Exit: `0`; `2` when the period is malformed or ends before it starts, the issue date is
malformed, or `--draft-only` and `--dry-run` are given together.

### `invoice list [--client CODE] [--status STATE] [--due-before DAY] [--out PATH]`

The office's first question - which invoices are open - with the balance of each: the number,
the client, the state, the dates, the total and what is still owed, newest first. Drafts and
voided invoices are left out unless `--status` asks for them. `--client`,
`--status` and `--due-before` narrow it, and `--out` writes the list to a delimited file for the
accountant or the credit controller.

The balance is the same figure `invoice show` prints and `report aging` buckets, so a list and a
single invoice cannot disagree.

Exit: `0`; `2` when a status nobody has, a malformed day, or an unknown client is given.

### `invoice write-off ID --reason TEXT --issued-on DAY`

`invoice issue ID [--on DAY]` issues a draft invoice and sets its due date from the client's
terms, counted from the issue date the invoice carries. `--on` re-dates it to the day it was
actually sent, which is often days after it was built, and the due date moves with it: an invoice
re-dated to the 3rd is due on the 3rd plus the terms. A day in the future is refused, because an
invoice dated tomorrow would be overdue before it was sent, and the invoice stays a draft when
the refusal happens.

Clears what an invoice still owes by crediting the whole balance, which is the accounting
way to drop a debt: the invoice keeps the total it was issued for, the credit note carries
the number and the reason an auditor asks for, and the status follows the balance rule to
settled. A client who paid part of it is credited only the rest - a write-off is not a
refund of money that arrived.

The reason is required and is what the credit note prints, because "written off" with no
explanation is an entry nobody can review.

Exit: `0`; `2` for an unknown invoice, or one that owes nothing.

### `invoice late-fee ID --as-of DAY --rate-bp N`

Charges simple interest on what an overdue invoice still owes, as its own document: a new draft
invoice with its own number, its own issue date and the client's terms as its due date, and one
surcharge line that names the invoice it is charged for, the days and the rate.

The interest is the balance times the annual rate in basis points times the days the invoice is
late, over a year, so a fee cannot compound on a fee that has not been charged yet. An invoice
that is not late, one that owes nothing, a rate outside `0`-`10000` basis points, and a fee that
rounds to nothing are all refused rather than charged.

The new invoice is a draft, so the account's credit ceiling is checked by the same rule every
other invoice passes through when it is issued.

Exit: `0`; `1` when the invoice is not late, owes nothing, or the interest rounds to nothing;
`2` when the day or the rate is malformed, or the invoice is unknown.

### `invoice discount ID --percent P --reason TEXT --issued-on DAY`

An early-settlement discount: a credit note for a percentage of what the invoice still owes on
the day, with a number and the reason, because that is what the invoice, the statement and the
tax report all read. A negative line hidden inside the invoice would not survive any of them.

The percentage is taken from the balance, not the total: a client who has already paid part of
the invoice is not given a discount on money they have already sent. A discount of zero, one over
a hundred percent, or one that rounds to nothing at this balance is refused rather than recorded
as an empty note.

Exit: `0`; `1` when the invoice is not open, owes nothing, or the discount rounds to nothing;
`2` when the percentage or the day is malformed, or the invoice is unknown.

### `invoice remove-line ID --position N`

The mirror of `invoice add-line`: takes one line off a draft invoice and recomputes the net, the
tax and the total from the lines that remain, so `net + tax = total` keeps holding and the
invoice's money is never adjusted in place.

Only a draft is edited, because an issued invoice is the document the client received. The last
line cannot be removed - a document that charges for nothing is a mistake in the record - and
the way to withdraw an invoice is `invoice void`, which keeps the number and says why.

Exit: `0`; `1` when the invoice is not a draft, or it would be left with no lines; `2` when the
invoice is unknown, the position is not on it, or the identifier is malformed.

### `invoice add-line ID --description TEXT --amount AMOUNT`

Adds a charge the system did not produce - a month of sample storage, a disposal fee, a
courier - as a `surcharge` line on a draft invoice. The net is the sum of the lines, the tax
is recomputed at the invoice's own rate and the total follows, so `net + tax = total` keeps
holding and the invoice cannot drift from its lines.

On an issued invoice the charge goes out as a separate invoice with its own number, and
`--taxable` or `--exempt` says whether it carries the tax rate of the first. The
amount must be positive for the same reason - a negative line is a credit with no number.

Exit: `0`; `2` for an unknown invoice, an issued invoice without `--taxable` or `--exempt`, or a
non-positive amount.

### `invoice correct ID --line N [--quantity N] [--description TEXT] --reason TEXT`

Corrects a line of a sent or paid invoice without editing the document. `--quantity` is the new
total quantity: a lower one credits the difference with its tax and frees the excess cash on its
receipt, a higher one issues a separate invoice for the difference. Both carry today's date and
the original price and tax rate. `--description` alone moves no money. `invoice show` lists every
correction with its day.

Exit: `0`; `1` or `2` when the invoice is a draft or voided, or the line is unknown.

### `invoice lines ID`

Lists what one invoice charged for, in the order it prints, with each line's quantity,
unit price and amount. The amounts add up to the invoice's net, which is what the tax was
applied to, so a client querying a figure can be answered line by line.

Exit: `0`; `2` for an unknown invoice identifier.

### `quote invoice QUOTE_ID --issue-date DATE`

Drafts the invoice for an accepted quote, at the prices the quote promised, before any
work is released: this is the advance-payment path. The invoice copies the quote's net,
tax rate and totals, its lines copy the quote's lines, and the due date is the client's
payment terms counted from the issue day.

Only an accepted quote is billed, the invoice cannot be dated before the quote, and a
quote is billed once - the invoice carries the quote's identifier under a unique index,
so a second attempt is refused by the check and by the database.

Exit: `0`; `2` for an unknown quote, a quote that was not accepted, a quote already
billed, a date before the quote, or a malformed date.

### `invoice payments ID`

Lists the payments applied to one invoice, oldest first, with the day each arrived and
the amount applied. Their amounts add up to the invoice's `paid_cents` - the figure the
balance rule subtracts from the total - so a reconciliation can be read from the invoice
side as well as from the payment side.

Exit: `0`; `2` for an unknown invoice identifier.

### `invoice credit ID --amount AMOUNT --reason TEXT --issued-on DAY [--line POSITION]`

Credits part of an open invoice back to the client. The credit reduces what the invoice
still owes; it does not pretend cash arrived and does not rewrite the total that was
issued. The amount is split into net and tax at the invoice's own rate.

`--line` names one line of the invoice, which is the case a laboratory meets most often:
one test was not chargeable and the rest of the visit still stands. A line credit cannot
exceed what that line charged, and the credits written against one line cannot add up to
more than it did, so no line is ever credited twice over.

Exit: `0`; `2` for a closed invoice, an amount larger than the balance or than the line,
a position the invoice does not have, or a malformed amount.

### `invoice remind ID --on DAY --channel CHANNEL [--note TEXT]`

Records that the client was reminded about an unpaid invoice. Channels: `email`,
`phone`, `letter`, `in_person`, `other`. The day must not be in the future, and the
invoice must be issued and still owe something: a paid, voided or draft invoice is not
being chased, and a reminder against it would make the chase list lie. The reminder is
audited with the outstanding amount at the time.

Exit: `0`; `2` for an unknown invoice, a day in the future, a settled invoice or an
unknown channel.

### `invoice reminders ID`

Lists the reminders recorded against one invoice, oldest first.

Exit: `0`.

### `report reminders --from DAY --to DAY [--client CODE] [--out PATH]`

The chase log read back: every reminder recorded inside the window, with the invoice, the route,
how many times that invoice has been asked about in total, and whether the money arrived
afterwards. `paid_after` is the day the invoice was settled if it has been, and empty if it has
not - which is the row the office acts on.

The settlement day is the day the last live allocation's payment was received, so a reversed
payment puts the invoice back among the ones that have not paid, and the report says so rather
than crediting a chase with money that never stayed.

Exit: `0`; `2` when the window ends before it starts, a day is malformed, or the client is
unknown.

### `report chase --at DAY [--client CODE] [--out PATH]`

The credit controller's sheet: every invoice past its due date on that day, oldest debt
first, with the amount still owed, the last day it was chased and how many reminders
have been sent. An invoice chased for weeks and an invoice nobody has touched look the
same in the aging report; they do not look the same here. `--out` writes the list as a
delimited file with the columns `invoice,client,due_date,days_overdue,outstanding_cents,
last_reminder_on,reminders`.

Exit: `0`; `2` for an unknown client code or a malformed day.

### `sample import --file PATH`

Registers every valid row of a CSV manifest and reports the rows it refused.
Columns: `client`, `code`, `matrix`, `collected_at`, and optionally `site` and
`notes` (any order; extra columns ignored). One transaction with a savepoint per
row, so a bad row is rolled back on its own and the good rows land.

Exit: `0` when every row landed; `1` when some rows were refused (the JSON
carries `failures` with the line number and the reason); `2` when the file is
missing or lacks a required column.

### `sample verify CODE --by NAME`

Record that a person checked the values on a resulted sample. Refused while a test on
the sample is still open, and while the sample is not `resulted`: a sample is resulted
when every test on it has a value, which the tool sets itself as the work finishes.
Exit: `0`; `1` when a test is open or the state refuses (`SP-1100`).

### `sample release CODE --by NAME`

Release a verified sample so its report may go to the client. Refused while a test is
open, while a value is still waiting to be verified, and while the sample is not
`verified`. A released sample is the one that can be archived or disposed of.
Exit: `0`; `1` when something on the sample is unfinished.

### `sample archive CODE`

Archive a released sample. Exit: `0`; `2` when the sample is not in a state the
machine allows (`SP-1004`).

### `sample dispose CODE`

Record that a retained sample was disposed of; this also writes a custody event.
Exit: `0`; `2` when the sample is not in a state the machine allows (`SP-1004`).

### `sample list [--status STATUS] [--client CODE] [--matrix MATRIX]`

Lists samples ordered by collection time, optionally for one client, one status and
one matrix.
Exit: `0`; `2` for an unknown client code or an unknown matrix.

### `sample show CODE`

Shows the sample and its custody trail. Exit: `0`; `2` unknown code.

### `sample timeline CODE [--out PATH]`

The sample record says what the sample is now and `sample show` says who held it; neither says what
the whole life looked like. This reads the five tables that hold the pieces into one list, oldest
first: the collection, the registration, the counter's decision, each custody hand-over, each test
ordered (with `rush` on the ones that paid for it), each hold extension, each result entered and each
one checked, and the invoice that carried the work.

Each row carries the instant, the kind of event, what happened, who did it and the detail that makes
the row worth reading - the value for a result, the reason for a hold, the amount for a charge. Two
events at the same instant keep a fixed order, so the same sample reads the same way twice.

Exit: `0`; `2` for an unknown sample code.

| `client update CODE [--name --email --phone --tax-bp --terms]` | Change a client's details; the account code is not editable and every change is audited. |
| `client credit-limit CODE --amount A [--clear]` | Put a ceiling on what an account may owe, checked when an invoice is issued. |
| `client credit-check CODE --amount A [--at DAY]` | Say whether an invoice of that size would pass the account's ceiling, and by how much it would not. |
| `client terms CODE --days N [--redate]` | Change the payment terms, and optionally move the due date of the client's open invoices to the new terms. |
| `client contact-add CODE --name NAME [--role --email --phone] [--primary]` | Add a person to a client account; the first one added is the one to ring first. |
| `client contact-list CODE` | The people on a client account, the one to ring first at the top. |
| `client contact-primary CODE --name NAME` | Move the first-call mark to another contact of the same account. |
| `client contact-remove CODE --name NAME` | Remove one contact; the account keeps the rest. |
| `client timeline CODE [--out PATH]` | Everything that happened on one account, oldest first. |

### `report due-weekday --from DAY --to DAY [--out PATH]`

`report capacity` says how much work comes in per working day and `report intake-weekday` says which
day the samples arrive; neither says which day the work falls due, and that is the day the rota is
built around. A due date on a Friday is work nobody is there to do, and a due date on a Sunday is a
promise made for a day the laboratory is shut.

Each row is a day of the week with the tests that fall due on it inside the window, the samples
behind them, and the day's share of the window's promises in basis points. A cancelled test is not a
promise and is left out. Rows come in the order of the week, Sunday first.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report client-cancel --from DAY --to DAY [--client CODE] [--out PATH]`

`report cancel-reasons` says why work was called off and `report capacity` says how much was ordered;
neither says which account keeps changing its mind, and that is the one the desk has to price. A
client who orders ten tests and calls off four pays for six and costs the laboratory the handling of
ten, so the cancellation rate is part of what their work is worth.

Each row is a client with the tests ordered in the window, the ones that were cancelled, the
cancellation share in basis points, and what the cancelled tests would have been worth at the price
they were ordered at. The largest share comes first, then the one that cost most.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report aliquot-gap --from DAY --to DAY [--client CODE] [--out PATH]`

`report aliquot-usage` says how many aliquots came out of each month's intake, which is a volume
question. This is the other half: of the parts prepared in the window, how many a test actually
names. A tube that was labelled, filled and never used cost a consumable and an analyst's minute,
and the account that leaves the most of them behind is the one whose handling is underpriced.

Each row is a client with the aliquots created for its samples in the window, how many of them a
test names, the unused count, and the unused share in basis points. A test can name an aliquot
created in an earlier window, so the used count is read from the tests ordered in the window and may
exceed the parts created in it; the unused count is never allowed below zero for that reason.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report instrument-qc --from DAY --to DAY [--out PATH]`

`report run-verdicts` reads the controls method by method, which is the quality manager's view, and
`report instrument-downtime` says when an instrument was out of service. Neither answers the question
a repair is booked on: the same method can be steady on one instrument and failing on another, and
an instrument that warns twice as often as its twin needs a service, not a new standard deviation.

Each row is an instrument with the controls recorded on its runs in the window, how many passed, how
many warned and how many failed, and the share that did not pass in basis points. A control recorded
on a run with no instrument named cannot be attributed and is left out. The instrument that failed
most comes first, then the one that warned most.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report receipt-weekday --from DAY --to DAY [--out PATH]`

`report receipts-month` says what came in and `report receipts` lists it; neither says which day of
the week it lands on. The cash desk is staffed by the day, so a fortnight of payments that all arrive
on a Thursday is a Thursday problem: the bank feed is read late, the allocation is done in a hurry,
and the clients who pay on the day nobody is reconciling wait longest for their receipt.

Each row is a day of the week with the payments received on it inside the window, what they came to,
and the day's share of the window's receipts in basis points. A reversed payment is not money and is
left out. Rows come in the order of the week, Sunday first.

Exit: `0`; `2` when a day is not a date or the window runs backwards.

### `report client-price-drift --from DAY --to DAY [--client CODE] [--out PATH]`

`report client-price` reads the mean price month by month, which shows the shape of a year but not
the answer to the question asked when a client rings about their bill: is this visit dearer than the
last one. This is the same client read twice, the mean price of a test in the window against the
window of equal length immediately before it, so a price list change, a discount that lapsed or a
rush surcharge that has become routine shows up as one number in cents.

Each row is a client with the tests billed in the window, the mean price per test, the same mean for
the period before, and the change in cents. The price is read off the invoice lines of invoices that
were not voided, so a credit note is not a price cut. A client with no billed test before the window
shows its whole mean as the change, and one with nothing billed now is left out. The client whose
price rose most comes first.

Exit: `0`; `2` when a day is not a date or the window runs backwards.
