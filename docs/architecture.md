# Architecture

## The shape

```
cli/            parse -> call -> format
  main.py         the click groups and commands
  render.py       text tables and JSON

domain/         rules, no storage, no wall clock
  quantity.py     measured values, units, qualifiers, limits
  qc.py           Westgard rules over control results
  intake.py       acceptance: seal, temperature, volume, hold time
  pricing.py      price lists, rush surcharges
  state.py        state machines for sample, test, run, result, invoice, payment

store/          SQLite
  db.py           connection, pragmas, transactions, savepoints
  migrations.py   append-only numbered schema files
  sql/            the schema itself
  clients.py      clients and sites
  samples.py      samples, receipt, custody
  sample_progress.py  how a sample's own status follows the work on it
  sample_records.py   the sample record, the matrix list, the row mapper
  catalog.py      analytes, methods, method-analytes
  catalog_records.py  the catalog records and their row mappers
  prices.py       negotiated prices and the list they live on
  price_lookup.py what a test costs, read for ordering, quoting and invoicing
  quotes.py       quotations and their pricing
  quote_state.py  sent, accepted, declined, expired
  quote_writer.py writing a quote document
  runs.py, runcontrol.py, run_verdict.py  a run's lifecycle and what its controls say
  results.py, result_records.py           values, verification, release
  reports.py, reports_due.py              turnaround and what the bench owes today
  audit.py        the audit trail

money.py        integer cents, exact parsing and splitting
clock.py        injected time
ids.py          prefixed ULID identifiers
errors.py       typed errors with stable codes and exit statuses
```

## The rules that hold the design together

**The domain does not know about SQLite.** `domain/` imports `errors`, `money`,
`clock` types and itself. It never imports `store/`. That is what makes the
Westgard rules and the limit comparisons testable without a database.

**One transaction per command.** The CLI opens the transaction; repositories
join it. A command that registers a sample, records its custody event and
audits the change either lands completely or not at all. Nested repository calls
join the outer transaction through savepoints.

**Check-then-write rules re-read inside the lock.** `BEGIN IMMEDIATE` takes the
write lock before the first read, so a uniqueness check followed by an insert
cannot interleave with another clerk's insert.

**One home per rule.** Input validation lives in `store/validation.py`, money
arithmetic in `money.py`, and a result's meaning in `domain/quantity.py`. When a
rule needs to change, it changes in one place.

**One home for what an invoice owes.** `domain/balance.py` is the only place
that subtracts paid and credited from a total:

    balance = total - paid - credited        (zero once the invoice is void)

The invoice record, the allocation check, the credit note, the aging report, the
revenue report and the CSV export all call it. A credit note never rewrites the
invoice's total, so `total = net + tax` keeps holding and the tax a credit
reverses stays visible in `credit_notes.net_cents` and `credit_notes.tax_cents`.
An invoice settled entirely by credit is `paid`: leaving it `issued` is what
makes a written-off invoice keep appearing in the receivables report.

**Exit codes are a contract.** `0` the question was answered, `1` the answer is
negative or partial, `2` the input or the environment cannot be used. Errors
carry stable codes (`SP-1000` and up) that scripts may branch on.

## Data flow for one sample

1. `specima sample register` creates a `samples` row in state `registered` and
   an audit entry.
2. `specima sample receive` evaluates intake: the seal, the temperature, the
   volume and the hold time counted from collection. Accepted samples move to
   `received`; rejected ones move to `rejected` with the reasons recorded and a
   custody event either way.
3. Ordered tests, runs, control results and analytical results attach to the
   sample. A result cannot be released while the run's controls fail, and a
   sample cannot be released before its results are verified.
4. An order saves the price and rush rate in force on the sample's collection date.
   Quoted work keeps the offer's price and tax rate. An advance bill covers later
   orders from that quote, including after the bill is reissued.

## Deliberate limits

* SQLite, single writer, one site. A laboratory with several benches writing
  at once wants a server database; the repository boundary is where that change
  would land.
* No user accounts. The actor is attribution, as `SECURITY.md` says.
* The aging and revenue reports read paid and credited **as they stand now**,
  not as they stood at the report's date: there is no ledger of invoice state
  over time, only the current row plus the allocation and credit-note dates.
  Asked for an earlier date, the buckets are computed for that date but the
  amounts are today's. This is a known limit, not an accident.
* Dates and instants are stored as ISO 8601 text, which SQLite sorts correctly
  and which survives a round trip through any other tool.
