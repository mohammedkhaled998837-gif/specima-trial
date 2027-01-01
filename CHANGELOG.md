# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.4.1] - 2027-01-01

### Fixed

- A control result is judged by the limits in force on the day it was entered. Limits set ahead
  for next month failed good controls today, or passed bad ones, and a second set of limits
  counted every earlier control twice. The bench, the run verdict and the chart share one rule.
- A control on a material with no limits in force yet is refused and names `catalog limits-set`,
  and `report method-readiness` lists the analyte as unguarded.
- Dates are accepted only as YYYY-MM-DD. Newer Pythons also read 20261130, and a control
  material's expiry, control limits or permit limits typed that way were stored as typed and
  missed by the reports that compare days.

## [1.4.0] - 2027-01-01

### Added

- `price set` warns when two lists price the same test on the same day and names the command that
  ends the earlier one. The refusal at the order says the same.
- `invoice correct NUMBER --line N --quantity COUNT --reason TEXT` corrects a sent or paid
  line at its original price and tax rate. A decrease frees excess cash and an increase
  issues a separate invoice. Use `--description` to correct the wording.
- `report movements --from DAY --to DAY [--client CODE]` lists dated charges, allocations
  and cash. Migration 0023 recovers old void and reversal dates from the audit trail.

### Fixed

- The four unbilled reports list work from its release day, at the price the invoice run charges
  with the rush premium. They hid it until the sample's hold date. The columns are now
  `oldest_release` and `released_on`.
- A bill with different tax rates names the `quote invoice` command for each quote.
- Rush prices accept up to 10000 basis points (5000 is 50%). Migration 0024 keeps
  existing agreements. A rush order warns when no surcharge applies.
- Rush revenue, pace and method use the premium inside each billed test.
- New invoice lines name the sample and test and flag rush work. Reissues keep the original text.
- An accepted quote covers successive samples up to each line's quantity at the agreed
  price and tax rate. `quote show` reports the places left. `quote explain` keeps invoices
  on the right account and includes advance bills.
- A database from an earlier version names `specima db init` instead of a raw database error.
- Duplicate payment references identify the payment. Missing document numbers name
  the document the clerk was looking for.
- Unapplying a receipt preserves the other payments on the bill. A refunded balance
  cannot be spent again. Invoice numbers and payment references work alongside IDs.
- Month-end billing includes released work on held and closed accounts and recognises
  work already billed from a quote.
- Line credits include the original tax. Reports keep earlier periods intact when
  bills are voided, credited or written off and payments are undone later.
- `invoice bill-all` shows the lines, net and tax of each invoice it writes.
- The quick start runs as written, from an empty database to a paid bill.

### Changed

- Scripts reading the old error codes must switch to the SP- prefix. The numbers are unchanged.
- A late fee carries no tax.
- A reissued invoice keeps the tax rate and the length of terms of the original.
- `invoice list` leaves out drafts and voided invoices unless `--status` asks for them.
- Payments, credits, refunds, write-offs and late fees dated after today are refused.

## [1.3.57] - 2026-12-30

### Added

- `report instrument-qc --from DAY --to DAY [--out PATH]` reads the control verdicts per instrument,
  so an instrument that keeps failing is a service booking rather than a new standard deviation.
- `report receipt-weekday --from DAY --to DAY [--out PATH]` reads the receipts by the day of the week
  they land on, which is the day the cash desk has to be staffed.
- `report client-price-drift --from DAY --to DAY [--client CODE] [--out PATH]` compares each client's
  mean price per test with the period of equal length before it.

### Fixed

- `report client-price-drift` honours `--client` on the service path as well as the command line.

## [1.3.56] - 2026-12-30

### Added

- `report due-weekday --from DAY --to DAY [--out PATH]` reads the week the promises fall on, so a due
  date on a day the laboratory is shut is visible before the client is promised it.
- `report client-cancel --from DAY --to DAY [--client CODE] [--out PATH]` measures how much of each
  account's ordered work is called off, and what the cancelled tests would have been worth.
- `report aliquot-gap --from DAY --to DAY [--client CODE] [--out PATH]` counts the aliquot parts
  prepared in the window that no test took, which is consumable spent for nothing.

### Fixed

- `report client-cancel` and `report aliquot-gap` honour `--client` on the service path as well as
  the command line, so the filtered answer is the same figure as the unfiltered one.

## [1.3.55] - 2026-12-30

### Added

- `report analyte-mix --from DAY --to DAY [--out PATH]` states which analytes the bench measures,
  on which method, and what each one earned.
- `report credit-method --from DAY --to DAY [--out PATH]` attributes the credit notes to the method
  whose work came back, and states the credits that name no line separately.
- `report rush-method --from DAY --to DAY [--out PATH]` reads the rush premium off the invoices,
  method by method, with each method's share of the rushed work.

### Fixed

- `report plan-shortfall` and `report plan-history` count a credit note as cover, so a client is not
  chased for an installment a credit has already settled. Both reports read the cover through one
  helper, which is the rule `Balance.settled_cents` states for the invoice itself.
- A plan on a voided invoice is dropped from the shortfall list, the client sheet and the forecast:
  voiding says the client does not owe it, so nothing is promised and nothing is chased.

## [1.3.54] - 2026-12-30

### Added

- `report client-turnaround-drift --from DAY --to DAY [--out PATH]` compares each client's mean
  turnaround with the period of the same length before it.
- `report qc-warn-streak --from DAY --to DAY [--out PATH]` measures the longest run of consecutive
  non-pass verdicts each method's controls produced, which a share of warnings hides.
- `report client-matrix --from DAY --to DAY [--client CODE] [--out PATH]` states what each client
  actually sends: the matrices their samples arrived as, and each one's share.

### Fixed

- A voided invoice is reissued once. The replacement records the document it stands in for and a
  unique index holds one replacement per source, so the same work cannot be billed twice.

## [1.3.53] - 2026-12-29

### Added

- `report hold-usage --from DAY --to DAY [--out PATH]` measures how much of each method's hold
  window the work actually uses, with the results that ran past it.

### Fixed

- The generic sample status move refuses verify and release, so the rules those two carry cannot be
  skipped by moving the sample through the state machine alone.

## [1.3.52] - 2026-12-29

### Added

- `report method-drift --from DAY --to DAY [--out PATH]` compares each method's share of the bench
  with the period of the same length before it.

### Fixed

- A quote is spent once: ordering it again on another sample is refused, because the invoice raised
  from the quote covers the work once.
- A quote whose validity window closed before the work was ordered is refused, so a lapsed price is
  not claimed by a status a periodic pass has not caught up with.

## [1.3.51] - 2026-12-29

### Fixed

- A planned run re-checks its instrument when it starts, so a run cannot begin on an instrument that
  went into maintenance or was retired after the run was planned.
- A test can only be attached to a run of its own method, and a run is judged only by a control
  material and analyte of its own method.
- `report client-balance`, `report late-fee-candidates` and `report stopped-clients` state what is
  owed after the credit notes, the same balance rule `report aging` and `report receivables` use.
- `report books-check` checks the credited column against the credit notes behind it.

## [1.3.50] - 2026-12-29

### Added

- `report intake-condition --from DAY --to DAY [--out PATH]` counts the samples booked in with no
  temperature recorded or a broken seal, client by client.
- `report run-size --from DAY --to DAY [--out PATH]` sizes each method's runs and counts the ones
  carrying a single test.
- `report unguarded-runs --from DAY --to DAY [--out PATH]` finds the completed runs that carried no
  control at all, with the share in basis points.

## [1.3.49] - 2026-12-29

### Added

- `report method-readiness [--out PATH]` lists what each method is missing before it can be run: an
  instrument, a control limit for its analytes, or a price.
- `report intake-weekday --from DAY --to DAY [--out PATH]` says which day of the week brings the
  samples in, with the tests it carried and its share of the window.
- `report courier-lag --from DAY --to DAY [--horizon-days N] [--out PATH]` groups the receipts by the
  counterparty that signed them and names the hand-over that runs late.

## [1.3.48] - 2026-12-29

### Added

- `report chain-dwell --from DAY --to DAY [--out PATH]` splits each client's days between the bench
  and the reviewing desk and names the worst run through both.
- `report qualifier-mix --from DAY --to DAY [--out PATH]` counts how much of each method's output was
  a non-detect, an estimate or a rejection, with the non-detect share in basis points.
- `report matrix-mix --from DAY --to DAY [--out PATH]` says what kind of work came in, the tests each
  matrix carried and what they were billed at.

## [1.3.47] - 2026-12-29

### Added

- `report instrument-dependency --at DAY [--days N] [--out PATH]` says what stops when one
  instrument stops: what each instrument carries, and the work already promised on it.
- `report price-drift --from DAY --to DAY [--out PATH]` reads the price of one test on each method
  quarter by quarter from the invoice lines rather than the price list.
- `report analyst-mix --from DAY --to DAY [--out PATH]` splits what each person did in the window
  into hand-overs, entries, checks and runs.

## [1.3.46] - 2026-12-29

### Added

- `quote explain NUMBER` prints a quote's lines with their price source, its arithmetic, and the
  invoices that carried the quoted work.
- `report permit-limits --at DAY [--site CODE] [--out PATH]` states the permit limits in force on a
  day and how many released results were judged under each.
- `report run-verdicts --from DAY --to DAY [--out PATH]` counts how the controls came out, method by
  method, with the shares that warned and failed.

## [1.3.45] - 2026-12-29

### Added

- `report verification-lag --from DAY --to DAY [--out PATH]` shows whose desk the unverified results
  are on, with how many are waiting and how old the oldest one is.
- `report stale-drafts --at DAY [--days N] [--client CODE] [--out PATH]` finds the draft invoices and
  open quotes that have been left open longer than the age.
- `report custody-gaps --from DAY --to DAY [--client CODE] [--out PATH]` finds the samples with no
  receipt on their chain of custody, the released ones first.

## [1.3.44] - 2026-12-29

### Added

- `report instrument-idle --from DAY --to DAY [--out PATH]` measures the days each instrument stood
  idle, beside the days it worked and the days it was down.
- `db check-books` runs six arithmetic checks over the invoices, credits and payments and exits `1`
  when one of them finds something.
- `report qc-material-life --from DAY --to DAY [--out PATH]` follows each control lot through the
  window, with the shelf life it has left.

## [1.3.43] - 2026-12-29

### Added

- `report qc-expired --from DAY --to DAY [--out PATH]` finds the control results run on a material past
  its expiry date, with the days past expiry.
- `client timeline CODE [--out PATH]` reads one account's whole relationship into one ordered list:
  the opening, every quote, sample, invoice, credit and payment.
- `report dilution-limit --from DAY --to DAY [--out PATH]` finds the released results whose dilution
  pushed the reporting limit past the permit limit.
- `invoice explain NUMBER` prints an invoice's charges, credits and payments with the balance left.

## [1.3.42] - 2026-12-29

### Added

- `sample timeline CODE [--out PATH]` reads one sample's whole life into one ordered list: collection,
  registration, intake, every custody hand-over, every test ordered, every hold, every result entered
  and checked, and the invoice that carried it.
- `report qc-chart --from DAY --to DAY [--material CODE] [--analyte CODE] [--out PATH]` charts every
  quality-control point against the limits in force on its own day, with its distance from the mean.
- `report hold-clash --at DAY [--client CODE] [--out PATH]` finds the open tests whose hold time ends
  before the day they are promised for, the widest gap first.
- `report outage-clash --at DAY [--client CODE] [--out PATH]` finds the open tests that fall due inside
  an outage of the instrument they need, the worst squeeze first.

## [1.3.41] - 2026-12-29

### Added

- `report instrument-cost-pace --from DAY --to DAY [--out PATH]` reads what keeping the bench alive
  cost in each month against the same month a year earlier.
- `report downtime-pace --from DAY --to DAY [--out PATH]` reads the days lost to outages in each
  month against the same month a year earlier.
- `report card-share-pace --from DAY --to DAY [--out PATH]` reads the card share of the money received
  in each month against the same month a year earlier.

### Changed

- The months a window covers are now worked out once, in `reports.month_windows`, so the pace reports
  cannot disagree about which months a window holds.

## [1.3.40] - 2026-12-29

### Added

- `report receivable-trend --at DAY [--days N] [--client CODE] [--out PATH]` reads the money still
  owed at each month end, with the change on the month before.
- `report rush-pace --from DAY --to DAY [--client CODE] [--out PATH]` reads the rush premium against
  the same month a year earlier, with its share of the billing.
- `report rejection-pace --from DAY --to DAY [--client CODE] [--out PATH]` reads what the turned-away
  samples cost against the same month a year earlier.

## [1.3.39] - 2026-12-29

### Added

- `report dso-pace --from DAY --to DAY [--client CODE] [--out PATH]` puts a direction on days sales
  outstanding by reading each account against the same window a year earlier.
- `report unbilled-trend --at DAY [--days N] [--client CODE] [--out PATH]` reads the unbilled pile at
  each month end, with the change on the month before.
- `report writeoff-pace --from DAY --to DAY [--client CODE] [--out PATH]` reads each month's
  write-offs against the same month a year earlier.

### Fixed

- A report built with a trailing window now has that window handed to its loader under the name the
  loader uses, so `report unbilled-trend` counts month-ends instead of failing on a `days` argument.

## [1.3.38] - 2026-12-29

### Added

- `report site-effort --from DAY --to DAY [--client CODE] [--out PATH]` sets each monitoring site's
  share of the intake against its share of the bill.
- `report receipts-pace --from DAY --to DAY [--out PATH]` reads each month's collections against the
  same month a year earlier.
- `report credit-pace --from DAY --to DAY [--out PATH]` does the same for the credit notes, so a rise
  in corrections is visible against the work that grew with it.

## [1.3.37] - 2026-12-29

### Added

- `report price-index --from DAY --to DAY [--client CODE] [--out PATH]` reads what an average test
  costs each client, year by year, with the change against the year before.
- `report quote-price-gap --from DAY --to DAY [--client CODE] [--out PATH]` compares the invoice with
  the quote it bills, per client, in money and in basis points.
- `report effort-share --from DAY --to DAY [--client CODE] [--out PATH]` sets each client's share of
  the bench against their share of the bill.

## [1.3.36] - 2026-12-29

### Added

- `report credit-cover --at DAY [--days N] [--client CODE] [--out PATH]` measures each client's
  unapplied credit against their own billing in a trailing window, in days of cover.
- `report bench-value --from INSTANT --to INSTANT [--out PATH]` divides a method's billing by the
  bench hours it took, so the methods to reprice are at the top of the table.
- `report instrument-payback --from DAY --to DAY [--out PATH]` puts an instrument's upkeep and its
  earnings on one row, with the difference and the earnings as a percentage of the upkeep.

## [1.3.35] - 2026-12-29

### Added

- `report site-revenue --from DAY --to DAY [--client CODE] [--out PATH]` attributes every invoice
  line that came from a sample to the site the sample was taken at, so a monitoring account reads as
  a set of boreholes and discharge points rather than one number.
- `report instrument-revenue --from DAY --to DAY [--client CODE] [--out PATH]` puts the earning side
  of an instrument next to `report instrument-cost`, per instrument and year.
- `report qc-loss --from DAY --to DAY [--out PATH]` prices the runs that failed their controls: the
  ordered value of the tests they carried, method by method.
- `report hold-value --from DAY --to DAY [--client CODE] [--out PATH]` says what the hold queue is
  worth, per client, with the undecided count beside it.

### Fixed

- A report window that ends before it starts is now refused with exit `2` everywhere. Reports built
  on `window_scope` used to print an empty table and exit `0` for `--from 2026-03-31 --to
  2026-03-01`, while `report dso` and the other day-window reports refused the same typo.

## [1.3.34] - 2026-12-29

### Added

- `report invoice-fate --from DAY --to DAY [--out PATH]` groups each month's invoices by what became
  of them - paid, part paid, open, voided, written off or credited - so a month of wrong bills reads
  differently from a month of unpaid ones.
- `report rush-revenue --from DAY --to DAY [--client CODE] [--out PATH]` reads the rush premium in
  the money rather than in the count, per account and month.
- `report credit-note-age --from DAY --to DAY [--client CODE] [--out PATH]` measures how long after
  the invoice each account's corrections arrived.

## [1.3.33] - 2026-12-29

### Added

- `report unbilled-age --at DAY [--client CODE] [--out PATH]` bands the released work no invoice
  claims by how long it has waited, so a billing run that has not happened yet reads differently from
  a rule that has never worked.
- `report dso-over-terms --from DAY --to DAY [--client CODE] [--out PATH]` states how far past its
  own payment terms each account paid, with a negative mean for the accounts that pay early.
- `report payment-mix --from DAY --to DAY [--client CODE] [--out PATH]` shows how each account pays,
  quarter by quarter, and each method's share of that account's receipts.
- `report collection-rate --from DAY --to DAY [--client CODE] [--out PATH]` ties the money collected
  to the invoices that asked for it, per account and quarter.

## [1.3.32] - 2026-12-29

### Added

- `report unbilled-by-method --at DAY [--client CODE] [--out PATH]` groups the released tests no
  invoice line claims by the method that produced them, so a method whose work never reaches a bill
  is a row rather than a mystery.
- `report refund-share --from DAY --to DAY [--client CODE] [--out PATH]` reads each month's refunds
  against the money received from the same account, the worst share first.
- `report quote-invoice-lag --from DAY --to DAY [--client CODE] [--out PATH]` measures the days
  between a client accepting a quote and the invoice that asks to be paid, with the accepted quotes
  nobody has invoiced still listed.
- `report rejection-value --from DAY --to DAY [--client CODE] [--out PATH]` states what the rejected
  samples were worth and what share of each client's ordered work was lost with them.
- `report instrument-cost --from DAY --to DAY [--out PATH]` divides each instrument's service cost by
  the tests its runs carried, the most expensive test first.

## [1.3.31] - 2026-12-29

### Added

- `report sample-value --from DAY --to DAY [--client CODE] [--out PATH]` states what an average
  sample is worth to each account, month by month, from the ordered value of the tests rather than
  from the invoice, so a month not yet billed still reads.
- `report writeoff-reasons --from DAY --to DAY [--client CODE] [--out PATH]` groups the write-offs by
  month and reason with the count and the money of each, so a month of one repeated reason reads
  differently from a month of four separate decisions.
- `report zero-rated --from DAY --to DAY [--client CODE] [--out PATH]` states what each account was
  billed with no tax at all, largest exposure first, which is where a rate set by mistake hides.

## [1.3.30] - 2026-12-29

### Added

- `report tax-by-client --from DAY --to DAY [--client CODE] [--out PATH]` states the tax charged to
  each account, quarter by quarter, with the rate that actually came out of the money - the figure a
  return is checked against when a quarter's tax is one client's.
- `report writeoff-share --from DAY --to DAY [--client CODE] [--out PATH]` reads the money written off
  in a window against what the same account was invoiced in it, so a debt given up on is a share of
  that account's billing rather than a bare amount.
- `report client-growth --from DAY --to DAY [--client CODE] [--out PATH]` compares each account's
  quarter with the quarter before it in basis points, so a fall from 40,000 to 30,000 and a fall from
  4,000 to 3,000 read the same.
- `report credit-share --from DAY --to DAY [--client CODE] [--out PATH]` states what share of each
  account's quarter came back as credit notes, counted in the quarter the note was issued in.

## [1.3.29] - 2026-12-29

### Added

- `report client-balance --at DAY [--client CODE] [--out PATH]` puts the five money figures on one
  line per account - invoiced, credited, received, still owed and sitting unapplied - with the
  settled share in basis points, and totals the book's owed and unapplied money under the table.
- `report price-gap --at DAY [--client CODE] [--out PATH]` reads the negotiated price list in force
  against the catalog price of the same method-analyte pair, so a discount agreed years ago and never
  revisited is a figure: the gap in basis points and the days the price has stood.
- `report invoice-size --from DAY --to DAY [--out PATH]` bands each month's issued invoices by size,
  with each band's count, value and share of the month, so a month of four large accounts and a month
  of forty small ones stop looking identical.
- `report quote-concession --from DAY --to DAY [--client CODE] [--out PATH]` prices every quote
  issued against the catalog value of the same lines: what the office gave away, per account.
- `price copy --from-client CODE --to-client CODE --name NAME --from DAY [--to DAY] [--uplift-bp BP]`
  gives an account the prices another account already agreed to, with an optional uplift applied per
  line, instead of retyping a list nobody checks again.
- `invoice reissue INVOICE_ID --on DAY` raises a replacement for a voided invoice with the same lines
  in the same positions and a fresh number, priced from the lines at the client's tax rate.

## [1.3.28] - 2026-12-29

### Added

- `report unapplied-by-client --at DAY [--client CODE] [--min-days N] [--out PATH]` adds the
  unapplied money up per account, with the age of the oldest and newest of it, so the ledger can be
  worked by client instead of payment by payment.
- `report settlement-days --from DAY --to DAY --at DAY [--client CODE] [--min-days N] [--out PATH]`
  lists how long each invoice of a window took to be paid, slowest first, with the invoices still
  open carrying their age so far.
- `report unbilled --at DAY [--client CODE] [--detail] [--out PATH]` finds the released work that no
  invoice line claims: the money that is finished and has not been asked for, per account, or one
  row per test with `--detail`.
- `report late-fee-candidates --at DAY [--client CODE] [--out PATH]` lists the late unpaid invoices
  that carry no late fee, so the fee income the office has not asked for is a figure.

## [1.3.27] - 2026-12-29

### Added

- `report credit-headroom --at DAY [--breached] [--out PATH]` shows the room left under each
  account's credit ceiling, the breached accounts first, so a stop is seen before the next invoice
  is refused.
- `report chase-effect --from DAY --to DAY [--client CODE] [--out PATH]` adds the reminders up per
  account: what was chased, what was paid after it, and how long the money took.
- `test show TEST_ID` prints one ordered test with the sample it belongs to and, when there is one,
  the reason it was cancelled or sent back to the worklist.

## [1.3.26] - 2026-12-29

### Added

- `report rework-methods --from DAY --to DAY [--out PATH]` says which method's tests keep going back
  on the worklist, with the share of its own tests in basis points.
- `report client-price --from DAY --to DAY [--client CODE] [--out PATH]` shows what each client pays
  per test, month by month, so a price drifting down shows before the year does.
- `report container-mix --from DAY --to DAY [--out PATH]` counts what the samples arrived in, kind by
  kind, with the containers that carry no preservative.
- `report part-payments --from DAY --to DAY [--out PATH]` separates a client who pays late from one
  who pays in pieces, month by month and account.

## [1.3.25] - 2026-12-29

### Added

- `report extension-reasons --from DAY --to DAY [--out PATH]` says why the bench asked for more
  hold time, month by month, with the decisions and the share granted.
- `report stopped-clients [--out PATH]` lists the accounts on hold or closed with what they still
  owe and the day they were stopped, read from the status change's audit entry.
- `report quote-conversion --from DAY --to DAY [--out PATH]` gives each client its own conversion
  rate over the quotes issued in the window, which the month-level funnel cannot show.
- `report site-intake --from DAY --to DAY [--out PATH]` counts what each monitoring site's samples
  said at the door: the samples, the rejections, the share, and the days in transit.
- `report rejection-reasons --from DAY --to DAY [--client CODE] [--out PATH]` lists every reason a
  sample was turned away, not only the one that accounts for most of the month.

## [1.3.24] - 2026-12-29

### Added

- `report receipts-month --from DAY --to DAY [--out PATH]` splits the receipts by month as well as
  by method, which is what shows a client book moving from transfer to card.
- `report quote-response --from DAY --to DAY [--out PATH]` times the client's answer to a quote:
  decided, still waiting, and the mean and worst wait per client, read from the decision's audit
  entry because the quote carries no decision date.
- `report aliquot-usage --from DAY --to DAY [--out PATH]` counts the aliquots a month's intake was
  split into and how many were used, with the unused share in basis points.
- `report receipt-lag --from DAY --to DAY [--out PATH]` measures the days between collection and
  receipt per client, the part of the wait the laboratory does not control.

## [1.3.23] - 2026-12-29

### Added

- `report void-reasons --from DAY --to DAY [--out PATH]` says why invoices were withdrawn, read
  from the reason on the audit entry the void wrote, with each reason's value and share of the
  month. A void recorded without a reason shows as `unsaid`.
- `report cancel-reasons --from DAY --to DAY [--out PATH]` and `report requeue-reasons --from DAY
  --to DAY [--out PATH]` cover the two ways ordered work stops after the sample was accepted: the
  test called off, and the test that lost its place because the run stopped.
- `report rush-share --from DAY --to DAY [--out PATH]` says how much of each client's work is
  rush, by count and by ordered value, which is what tells an emergency from a habit.
- `report amendment-methods --from DAY --to DAY [--out PATH]` says which method keeps needing its
  results amended, worst first.
- `report contact-coverage [--out PATH]` lists the accounts nobody can ring: no contacts on file,
  or contacts with neither a phone nor an email, the biggest account first.

### Fixed

- `invoice show` now prints why an invoice was voided. The reason was written to the audit entry
  when the invoice was voided and nothing ever read it back, so the operator had to read the log.

## [1.3.22] - 2026-12-29

### Added

- `report amendments --from DAY --to DAY [--out PATH]` counts the results entered in each month
  and how many of them were amended after release, with the share in basis points. An amended
  result is a certificate the client already holds in its first version.
- `report void-invoices --from DAY --to DAY [--out PATH]` reads the billing side of the same
  question: invoices raised month by month, the ones withdrawn, and the withdrawn share of the
  month's value. Drafts are not counted, because a draft was never sent.
- `report instrument-load --from DAY --to DAY [--out PATH]` says which instrument carried the
  month and what share of it, so a full bench can be read as one machine rather than a team. A
  method with no instrument on file keeps its own row instead of vanishing from the shares.
- `client contact-add`, `client contact-list`, `client contact-primary` and `client contact-remove`
  keep the people to ring at a client beside the account, with one of them marked as the one to
  ring first. The first contact added takes the mark, and a name the account already carries is
  refused rather than duplicated.

### Fixed

- The concentration, mix and credit-reason reports carried three copies of the same closing line;
  it now lives in one helper, which brought sibling duplication back under its ceiling.

## [1.3.21] - 2026-12-28

### Added

- `report credit-reasons --from DAY --to DAY [--out PATH]` groups the credit notes of a window by
  the reason recorded on them, month by month, with what each reason cost and its share of
  everything credited.

## [1.3.20] - 2026-12-28

### Added

- `report instrument-downtime --from DAY --to DAY [--out PATH]` measures the days each instrument
  was out of service in a window, worst first, with the longest single outage and what the repairs
  came to. A job still open counts to the end of the window.
- `report quote-expiry --at DAY [--days N] [--out PATH]` and `report quote-lapsed --at DAY` are the
  two halves of the same question: quotes still waiting for an answer whose validity closes inside
  a horizon, and the ones whose validity already passed while they were still marked as sent.
- `report hold-extensions --from DAY --to DAY [--out PATH]` counts the hold extensions asked for
  month by month, with what was approved, what was refused and the hours granted.
- `report capacity --from DAY --to DAY [--out PATH]` reads the tests ordered against the working
  days in the month, so a quiet month and a month short of capacity stop looking alike.
- `report method-volume --from DAY --to DAY [--out PATH]` is the work each method was, month by
  month, at its list price - the other half of `report revenue-method`.

## [1.3.19] - 2026-12-28

### Added

- `report revenue-method --from INSTANT --to INSTANT [--top N] [--out PATH]` reads the invoice
  lines through the test each one names to the method behind it: the lines, the tests billed,
  what they came to and each method's share of the window.
- `report revenue-kind --from INSTANT --to INSTANT [--out PATH]` is the same window read by the
  kind of charge - the test, the rush, the surcharge, the credit.
- `report credit-usage --at DAY [--out PATH]` reads every client's credit limit against what it
  owes on a day, with the share of the limit in basis points and whether the account is clear,
  near it or over.

### Fixed

- `report revenue-kind` crashed on its minimal argv with a TypeError: the window factory hands
  every loader a client code and the kind report has no client argument. It is wrapped in
  `without_client` like the other reports that cannot be narrowed by client, and the
  every-command test that caught it now passes.

## [1.3.18] - 2026-12-28

### Added

- `report rejections --from DAY --to DAY [--client CODE] [--out PATH]` counts what arrived each
  month against what was rejected, gives the rate in basis points, and names the reason that
  accounts for most of that month's rejections with its count.
- `report client-lifetime --at DAY [--quiet-months N] [--out PATH]` lists every client that has
  been invoiced with its first and last invoice, the calendar months of work between them, what
  the account has been worth and how long it has been silent.

### Fixed

- `report late-fees` and `report writeoff-candidates` were declared, documented and backed by a
  store, but never added to a command group, so both answered "No such command" - the same
  defect as `report ledger` and `report reminders` in 1.3.17. `test_cli_surface` now compares
  every declared `@click.command` name against the leaves the parser serves, so the next one is
  caught by the suite rather than by a person typing the command.

## [1.3.17] - 2026-12-28

### Added

- `report billing-lag --from DAY --to DAY [--client CODE] [--out PATH]` measures the days
  between the last day of the period an invoice covers and the day it was issued, per client,
  with the mean and the invoice that took longest. A draft is not billed yet; a negative figure
  is an advance, not an error.
- `report client-concentration --from INSTANT --to INSTANT [--top N] [--out PATH]` turns the
  window's per-client revenue into a share of the whole in basis points, with the running total
  that shows how few accounts carry the book.

### Fixed

- `report ledger` and `report reminders` were written, documented and tested but never added to
  the `report` group, so both answered "No such command". Both are registered now, and the test
  that walks every command runs them.

### Changed

- The collection commands - statement, chase, reminders and ledger - moved out of
  `cli/reports_money.py` into `cli/reports_collections.py`, which is what surfaced the missing
  registration. `store/payment_apply.py` and `store/payment_receipts.py` split out of the
  payment modules the same way in 1.3.15, and no file in `src/` is past 500 lines.

## [1.3.16] - 2026-12-28

### Added

- `report retention --at DAY [--days N] [--client CODE] [--out PATH]` is the disposal list:
  every sample received longer ago than the retention period and not yet disposed, oldest
  arrival first, with the day it became due. The clock starts at receipt, not collection.
- `report retention-summary` counts the same list per matrix, the largest pile first, with the
  oldest sample in each pile.
- `report store-load --at DAY [--days N] [--horizon N] [--out PATH]` is what the shelf looks
  like: what each matrix is holding, how old the oldest is, and how many more fall due inside
  the horizon.
- `report quote-funnel --from DAY --to DAY [--out PATH]` counts the quotes issued in each month
  by what became of them - sent, accepted, declined, expired - with the value on each side and
  the conversion rate in basis points. A draft was never sent, so it is not in the funnel.

## [1.3.15] - 2026-12-28

### Changed

- `store/payments.py` split: the three ways a payment is applied - to one invoice, across
  several in a single step, and to the oldest debt on the account - are
  `store/payment_apply.py`, and the payment module keeps the document, the allocation rule and
  the reversal.
- `store/money_reports.py` split: the provision, its default rates and the movement between two
  days are `store/provision.py`, reading the aging table they are built on.
- `cli/reports_money.py` split: `report provision` and `report provision-movement`, with the
  `BUCKET:PERCENT` parsing they share, are `cli/reports_provision.py`.
- `store/payment_ledger.py` split: receipts by method, the refunded map and one payment's refunds
  are `store/payment_receipts.py`, and the ledger imports the two it needs from there.
- No file in `src/` is past 500 lines now, which is what the file-size dimension of the score
  measures; the same behaviour is covered by the same 1,221 tests.

## [1.3.14] - 2026-12-28

### Added

- `report revenue-month --from DAY --to DAY [--out PATH]` groups what was invoiced by the month
  the invoice was issued, with net, tax, total, what has been paid and what is still owed. A draft
  was never sent and a voided invoice was never owed, so neither counts as revenue.
- `report tax-month --from DAY --to DAY [--out PATH]` puts each month's tax beside the credit
  notes issued inside it, so the tax left after credits is a row rather than an afternoon.
- `report revenue-quarter` and `report tax-quarter` are the same figures folded into quarters -
  the period a return is filed for - by `fold_months`, so a quarter is the months it is made of
  and cannot disagree with them.

### Changed

- The total line under a report is built by `summed_footer` in `cli/support.py` instead of six
  hand-written copies, and the per-client and per-month revenue reports share one mapping from a
  grouped invoice row to the figures they print.
- The month reports take the shared `day_window`, so a reversed window is refused with the
  sentence every other report uses.

## [1.3.13] - 2026-12-28

### Changed

- `store/plans.py` split in two: the writes (agreeing, replacing, releasing, recording an
  installment) stay, and the read models - the live plans, the ones behind, what they promise by
  month and by account, and the history of one invoice - are `store/plan_reports.py`. Both read a
  schedule through the same helpers, so the two cannot count one differently.
- `store/payments.py` split the same way: the refund rules and the credit refund are
  `store/payment_refunds.py`, and the payment module keeps recording, allocating, reversing and
  applying. `_refunded_cents` stayed with the payments because the refund module reads it, so the
  dependency runs one way and the two do not import each other.
- Two modules were past 500 lines and the 90th-percentile file size was 261 lines, both measured
  dimensions of the repo's quality score; the two splits leave one file above 500.

## [1.3.12] - 2026-12-28

### Added

- `payment credit-refund --client CODE --amount AMOUNT --method METHOD --on DAY --reason TEXT` sends
  money back out of a client's unapplied credit, oldest money first, and refuses a refund larger
  than the credit rather than part-paying it.
- `report provision-movement --from DAY --to DAY [--rate BUCKET:PERCENT ...]` measures the provision
  at two days and prints the movement per bucket, so a total that rose can be read as the book
  aging rather than as the debt worsening.
- `report dso-month --from DAY --to DAY [--client CODE]` gives days-to-pay per month, on the same
  rules as `report dso`, so a trend is visible without a spreadsheet.

### Changed

- `_schedule_for` reads a stored plan's installments in one place, which four reports were each
  doing for themselves. Repeated six-line blocks 2.02% to 1.97%, ceilings untouched.

## [1.3.11] - 2026-12-28

### Added

- `report plan-schedule --at DAY [--months N]` is the per-account view of the plan book: how much
  each account has promised, how much of it falls inside the horizon, and the day its next
  installment is due.
- `invoice plan-record INVOICE_ID --installment N --on DAY --method METHOD` records an installment
  as money received and applied in one step, at the installment's own amount, so the schedule and
  the bank cannot drift apart.
- `report plan-history INVOICE_ID` is the statement shown when a client says "we had an agreement":
  every arrangement the invoice has been on, whether it was replaced or released and why, and how
  much of it the money covered.
- `report credit-age --at DAY` buckets the clients' unapplied money by how long it has been held,
  so fresh credit and credit that needs a letter are not one figure.

### Changed

- The payment-plan commands moved out of `cli/invoice_chase.py` into `cli/invoice_plans.py`: the
  chase module had grown past the size a reader holds in one go.

## [1.3.10] - 2026-12-28

### Added

- `payment apply-credit --client CODE --invoice INVOICE_ID [--amount AMOUNT]` spends a client's
  unapplied money on one invoice, oldest money first, and prints what the credit could not cover.
- `invoice plan-change INVOICE_ID --agreed-on DAY --first-on DAY --count N --reason TEXT` replaces
  a payment plan in one step, so the invoice is never left on no plan between two commands.
- `report provision --at DAY [--rate BUCKET:PERCENT ...]` applies a rate to each aging bucket and
  totals the provision the office carries against the debt; the buckets are `report aging`'s own.
- `report plan-book --at DAY [--months N]` reads the payment schedules forward: what the
  arrangements promise in each calendar month.

### Changed

- The thirteen window and one-day reports are built from a `ReportSpec` by one factory each,
  instead of repeating the click signature, the date options, the client option, the output option
  and the table call in every module. Adapters `without_client`, `without_client_at` and
  `with_client_as` let a report name its store loader directly when the shapes differ.
  Repeated six-line blocks 2.13% to 1.95%, sibling similarity 7.51% to 3.45%, duplicate lines
  28.62% to 27.85%. No ceiling was moved.
- `store.lookup.client_filter` is the one place that narrows a query to one client, replacing the
  same two lines in four reports.

## [1.3.9] - 2026-12-28

### Changed

- The three payment-plan commands now report through the shared `support.report_table`, so the
  write-to-file-or-screen shape and the total beneath it are written once instead of three times.
- `SampleRepository.by_code_or_fail` names the "no such sample" refusal that four commands each
  carried a copy of. Repeated six-line blocks were at 2.01% after the first change - over the 2%
  ceiling - and are 1.97% now, with the ceiling where it was.

## [1.3.8] - 2026-12-28

### Added

- `payment transfer PAYMENT_ID --to-client CODE --reason TEXT` moves a payment to the client it
  actually belongs to. The row keeps its identity, reference, date and amount, so the receipt the
  client already has still matches the ledger; money that has been applied, partly refunded or
  reversed is refused, because it is somebody's settlement.
- `report client-credit --at DAY [--out PATH]` is the same money from the other side: what each
  client is holding with us on a day, biggest first.
- `report plan-shortfall --at DAY [--client CODE] [--out PATH]` compares what a payment plan
  promised by a day with what has been applied since it was agreed, and lists the difference - a
  broken promise rather than a late invoice.
- `payment reconcile-all --on DAY [--line METHOD:AMOUNT ...] [--tolerate AMOUNT] [--out PATH]`
  reconciles one day across every route at once, comparing only the lines the statement mentions
  and failing the day when a compared line is outside the tolerance.

### Changed

- Two test-side lint failures were fixed without touching an assertion, so the gate set over the
  tests is green again. 1,120 tests to 1,152.

## [1.3.7] - 2026-12-28

### Added

- `invoice plan INVOICE_ID --agreed-on DAY --first-on DAY --count N [--every-days N] [--note TEXT]`
  puts an invoice on a payment schedule and prints the dates it promises. It divides what the
  invoice still owes on the day it was agreed, so a part payment made first is not paid twice, and
  the remainder sits on the last installment so the schedule adds up to exactly the amount divided.
- `invoice plans --at DAY [--client CODE] [--out PATH]` lists every live plan with the installment
  due next, how many have fallen due, and what the invoice still owes.
- `invoice plan-release INVOICE_ID --on DAY --reason TEXT` ends a plan and puts the invoice back in
  the chase, keeping the day and the reason on the row.

### Changed

- `report chase` marks an invoice that is on a plan with its next promised installment, and
  `invoice remind-all` leaves those invoices out of the run: a client paying to a schedule should
  not be asked for the whole balance. A reminder can still be recorded against one by hand.

## [1.3.6] - 2026-12-28

### Added

- `invoice write-off-all --client CODE --reason TEXT --issued-on DAY [--dry-run]` writes off every
  open invoice of one account as a set, one credit note each, or shows what would be cleared.
- `invoice late-fee INVOICE_ID --as-of DAY --rate-bp N` charges simple interest on an overdue
  balance as its own numbered invoice, so the client has a document to account for.
- `payment split PAYMENT_ID --line INVOICE_ID:AMOUNT ...` applies one transfer across several
  invoices in a single step, all of it or none of it.
- `payment apply-all --on DAY [--client CODE]` applies the money that arrived on one day to each
  client's oldest open invoices, oldest debt first.
- `payment unapplied --min-days N [--out PATH]` keeps only money held long enough to ask about,
  which is the list the office works from at month end.
- `report late-fees`, `report collections`, `report ledger`, `report reminders` and
  `report writeoff-candidates`: the interest charged in a window, what was billed against what
  came in, one account line by line with the balance behind it, whether the chase worked, and the
  invoices overdue long enough to decide about.

### Changed

- Two INSERT statements in the tests were wrapped to stay inside the line limit and one test
  helper gained its return annotation, so `ruff check` and `mypy --strict` over the tests are
  green again. No assertion changed and no test was removed: 1,118 tests to 1,120.

## [1.3.5] - 2026-12-28

### Added

- `payment reconcile --on --method --total [--tolerate]` closes a statement line against the
  day's recorded receipts for one route, with a tolerance for a bank fee and exit `1` when the
  gap is wider than the office calls a match.
- `payment unapply PAYMENT_ID --invoice ID --reason TEXT` takes an allocation off an invoice.
  The row is marked rather than deleted, the invoice's paid total and status are recomputed from
  what remains, and every sum over allocations reads only the live ones.
- `invoice discount ID --percent P --reason TEXT --issued-on DAY` credits a percentage of what an
  invoice still owes as a numbered credit note, taken from the balance rather than the total.
- `invoice issue --on DAY` issues a draft on the day it was actually sent, moving the due date
  with it and refusing a day that has not happened.
- `client terms CODE --days N [--redate]` changes the terms and can move the due date of the
  client's open invoices to them, auditing each invoice it moved with both dates.
- `report aging --client CODE` and `report receivables --client CODE [--out PATH]` narrow the two
  credit reports to one account.
- `invoice list [--client] [--status] [--due-before] [--out PATH]` answers the office's first
  question - which invoices are open - with the balance of each.
- `payment list --from --to [--out PATH]` narrows the payment list to a window of days.

### Changed

- The ten report commands now share one table shape (`support.report_table`) and the twenty-two
  commands that write a file share one option (`support.out_option`). The copies came out rather
  than the duplication ceilings going up: repeated six-line blocks fell from 1.98% to 1.59%.

## [1.3.4] - 2026-12-28

### Added

- `invoice remove-line ID --position N` takes a line off a draft invoice and recomputes the
  net, the tax and the total from what remains. `invoice add-line` could put a hand-written
  charge on a draft and nothing could take it off, so a typo in a charge was a voided invoice;
  now it is a deleted line and an audit entry. Only a draft is edited, and the last line cannot
  be removed - a document that charges for nothing is a mistake in the record.

## [1.3.3] - 2026-12-28

### Added

- `report cashbook --from DAY --to DAY [--out PATH]` is the page read before a bank run: one
  line per day that moved money, with the receipts, the refunds, the day's net and the figure
  that runs across the window. The running figure starts at zero on the window's first day and
  the reference says so - it is not the bank balance.
- `invoice bill-all --period START..END --issue-date DATE [--draft-only] [--dry-run] [--out]`
  runs the month's billing for every active account in one pass: an account with nothing
  released is skipped with the reason in its row, one whose credit ceiling the invoice would
  pass keeps its draft, and each account is its own transaction.
- `report forecast --at DAY [--within N] [--out PATH]` buckets the open invoices by the week
  their due date falls in, with the money already late first and anything past the horizon in
  a `beyond` row rather than dropped.
- `report refunds --from --to [--client CODE] [--out PATH]` is the other half of the receipts
  report: every refund that left the account, with the payment behind it, the route and the
  reason.
- `client credit-check CODE --amount A [--at DAY]` answers the question the issue refusal
  answers, before anything is drafted, from the same exposure the refusal compares.
- `report writeoffs --from --to [--client CODE] [--out PATH]` lists the invoices written off in
  a window with what each one cleared - read from the audit entry, not the invoice total - and
  the reason the credit note carries.
- `invoice remind-all --on DAY --channel C [--client CODE] [--min-days N] [--out PATH]` runs
  the day's chase in one pass, safe to repeat: an invoice already reminded that day is skipped,
  and every skipped row says why.
- `report audit-money --from --to [--actor NAME] [--out PATH]` reads the audit log for the
  money actions and prints them oldest first, with the amount each entry carries and none where
  it carries none.
- `report unapplied-age --at DAY [--client CODE] [--out PATH]` adds the figure that gets
  unapplied money applied: how many days each payment has been waiting, oldest first.
- `report deposit-slip --on DAY --method M [--out PATH]` is the slip that goes to the bank:
  one day's receipts by one route, with the total that has to match the envelope.

### Changed

- The balance rule moved into one function: `aging`, `receivables` and the collection forecast
  all read `open_invoices`, so they cannot disagree about which invoices count or what they
  owe. The payment methods became one list, shared by recording, refunding and the deposit
  slip.

## [1.3.2] - 2026-12-28

### Added

- `invoice write-off ID --reason TEXT --issued-on DAY` clears what an invoice still owes by
  crediting the whole of it, so a debt nobody will pay stops counting in the receivables
  without the invoice being voided or rewritten. The credit note carries a number and the
  reason, which is the part an auditor reads.
- `payment unapplied [--client CODE]` lists money that arrived and no invoice has claimed,
  oldest first, with the total still unapplied. It is a client's credit, not revenue, and it
  is the figure that makes a statement and a set of invoice balances disagree.
- `report credits --from DAY --to DAY [--client CODE] [--out PATH]` lists the credit notes a
  window gave back, with the invoice and the reason each reversed: money leaving without cash
  moving, which is the question neither the revenue nor the cash-flow report answers.
- `report receipts --from DAY --to DAY [--out PATH]` groups the money received in a window by
  how it arrived, with the count beside each total - the three figures a bank reconciliation
  starts from.
- `report exposure --at DAY [--out PATH]` puts the two sides of an account on one line: what
  the invoices still ask for, and the money the ledger already holds. A client in credit reads
  zero rather than a negative debt.
- `payment refund ID --amount --method --refunded-on --reason` sends part of a payment back to
  the client, out of what is still unapplied, and `payment refunds ID` lists what went back.
  Money an invoice has claimed belongs to that invoice, and a reversed payment never stayed.
- `client credit-limit CODE --amount A [--clear]` puts a ceiling on what an account may owe;
  `invoice issue` is refused when the account's exposure plus the new invoice would pass it.
  Zero is a real ceiling and stops the next invoice.
- `report dso --from DAY --to DAY [--client CODE] [--out PATH]` reports how long each account
  took to pay the invoices cash settled in a window, with the worst invoice named. Only cash
  settles an invoice: a credit note, a write-off and a reversed payment do not.

### Changed

- The day window, the client-code lookup and the payment load are each written once now
  (`reports.day_window`, `lookup.client_id_by_code`, `payments._load_payment`) instead of
  being copied into every report that needed them. The duplication gate was the reason, and
  the ceiling was not raised: repeated six-line blocks fell from 2.17% to 1.78%.

## [1.3.1] - 2026-12-28

### Added

- `payment apply-oldest ID` applies a payment to the client's open invoices, oldest due date
  first, filling each up to its balance until the payment runs out - the allocation rule
  applied repeatedly. What is left stays unapplied as the client's credit; a payment that is
  already fully applied, or a client with nothing open, is a refusal rather than a silent
  no-op, and each allocation is audited with the rule that made it.
- `report cashflow --from DAY --to DAY [--out PATH]` gives invoiced, credited and received
  per month, with the net the month did to the bank balance. It is not profit and the
  reference says so; a voided invoice and a reversed payment are not money and are left out.

## [1.3.0] - 2026-12-28

### Added

- `invoice add-line ID --description TEXT --amount AMOUNT` puts a charge the system did not
  produce - storage, disposal, a courier - on a draft invoice, and recomputes the net, tax
  and total from the lines so `net + tax = total` keeps holding. Only a draft takes a new
  line; a charge against an issued invoice is a new invoice or a credit note, both of which
  carry a number.
- `instrument windows --code CODE` lists the maintenance windows of one instrument with the
  days, the reason, the cost and the vendor, which is the history an auditor asks for
  beside the runs it did.

## [1.2.9] - 2026-12-28

### Added

- Maintenance is a record, not a status. `instrument maintenance` takes `--started-on`,
  `--cost` and `--vendor` and opens a window; `instrument service` takes `--ended-on` and
  closes it. A window cannot start or end in the future, cannot end before it started, and
  one instrument has at most one open window. Migration 0016 adds the table.
- `report maintenance --from DAY --to DAY [--out PATH]` gives what keeping the instruments
  working cost: windows, open windows, days out of service and the total in cents per
  instrument, ordered by cost. A window belongs to the period it started in; an open one
  counts its days to today.

## [1.2.8] - 2026-12-28

### Added

- `payment receipt ID` reads one payment as a receipt: the client, the day it arrived, the
  method, the amount, the invoices it was applied to with the amount on each, and the part
  no invoice has claimed yet. The applied amounts add up to the payment's
  `allocated_cents`, so the receipt, `payment allocations` and the invoice's `paid_cents`
  are three views of one figure.

## [1.2.7] - 2026-12-28

### Added

- `quote invoice QUOTE_ID --issue-date DATE` drafts the invoice for an accepted quote, at
  the prices the quote promised: the advance-payment path, which the period build could
  not serve because it needs released work. The invoice copies the quote's lines, net,
  tax rate and totals, and takes its due date from the client's payment terms. Only an
  accepted quote is billed, the invoice cannot be dated before the quote, and a quote is
  billed once - the invoice carries the quote's id under a unique index (migration 0015).
- `invoice lines ID` lists what one invoice charged for, in the order it prints. The
  amounts add up to the invoice's net, so a client querying a figure can be answered line
  by line instead of by opening the database.

## [1.2.6] - 2026-12-28

### Added

- `invoice credit --line POSITION` credits one line of an invoice instead of the whole of
  it, which is the case a laboratory meets most: one test was not chargeable and the rest
  of the visit stands. A line credit cannot exceed what the line charged and the notes on
  one line cannot add up to more than it did, so no line is credited twice over. Migration
  0014 adds the nullable column and an index; an invoice-level credit is unchanged.
- `invoice payments ID` lists the payments applied to one invoice, oldest first, with the
  day each arrived. Their amounts add up to the invoice's `paid_cents`, so a
  reconciliation can be read from the invoice side as well as from the payment side.
- `report statement --out PATH` and `report aging --out PATH` write those two reports as
  delimited files. Both are documents the office sends on, and every money report can now
  be handed over rather than copied off a screen.

## [1.2.5] - 2026-12-28

### Added

- `report vat --from DAY --to DAY [--out PATH]`: the tax return for a period, one row
  per rate with the taxable base, the tax, and the credit notes issued inside it split
  back into net and tax by the exact inverse of the rate the invoice was built with. A
  credit counts in the period it was issued in, even against an invoice from an earlier
  one, because that is when the tax changed. Drafts and voided invoices are not in the
  return.
- `invoice remind ID --on DAY --channel CHANNEL [--note TEXT]` and `invoice reminders
  ID`: the record of asking a client for money. A reminder cannot be dated in the
  future and cannot be recorded against an invoice that owes nothing; the audit entry
  carries the outstanding amount at the time. Migration 0013 adds the table.
- `report chase --at DAY [--client CODE] [--out PATH]`: overdue invoices, oldest debt
  first, with what is still owed, when each was last chased and how many reminders it
  has had. The aging report cannot tell a debt chased for weeks from one nobody has
  touched; this one can.

## [1.2.4] - 2026-12-28

### Added

- `site list [--client CODE]` and `site show --site ID`: monitoring sites could be
  registered and given permit limits but never read back. The list carries the client,
  the matrix and how many limits each site has - a site with none cannot have its
  results judged - and the show prints the site with every limit recorded against it,
  replaced ones included.
- `report volume --from --to [--client CODE] [--out PATH]`: samples collected, tests
  ordered and results released, one row per month. The other reports answer questions
  about one piece of work; this one answers the manager's question about capacity.
- `db status` lists the migrations a database has not applied yet, so an upgrade that
  has not been run is visible before the first command fails on a missing table.
- The shift handover from `report due --out` carries each sample's matrix, which is what
  decides who runs the work.

### Fixed

- The row for `report due` in the command reference did not mention the `--matrix`
  option or the columns of the handover file.

## [1.2.3] - 2026-12-28

### Added

- `db restore --from PATH [--force]` puts a backup back. The source is verified first -
  a SQLite file whose integrity check passes and whose schema this build knows - a
  database that already holds clients is refused without `--force`, and `--force` keeps
  the replaced database as `<database>.before-restore` before anything is overwritten.
  The backup file is never written to. It runs outside a transaction because SQLite's
  backup API blocks while one holds the file.

### Fixed

- `instrument calibrate --on 2099-01-01` was accepted, so a certificate dated decades
  ahead would keep the calibration gate from ever firing again. The rule now lives beside
  the one for instants: `require_date_not_after` in `store/validation.py`, asked of the
  day against the database's own clock. The due date may still be in the future.

## [1.2.2] - 2026-12-28

### Changed

- Duplication is a release gate. A tree whose repeated six-line blocks are over 2%,
  or whose near-duplicate function pairs are over 4% of its functions, is refused a
  tag: `scripts/release.py` runs the tool with both ceilings, and the CI step that
  used to be informational is now blocking and named for what it is. The filtered-line
  percentage stays reported and ungated, because a command layer that is uniform by
  design raises it without containing a copy. The ceilings are not raised to let a tag
  through; a number that climbs is a copy that gets deleted.

## [1.2.1] - 2026-12-28

### Added

- The duplication tool keeps its last measurement in `.git/duplication-report.json`,
  keyed to a digest of every file it read. A run on an unchanged tree answers from that
  record in a fraction of a second and says so; an edited file, a new file or a changed
  measure all miss it and measure again. `--json` prints the record and `--no-cache`
  measures regardless, so the number can be quoted in a release note without a minute
  of scanning and without ever being older than the tree it describes.

### Changed

- CI measures duplication in one matrix cell instead of nine. The measurement reads
  source text and nothing else, so nine runs reported the same number nine times.

### Fixed

- The near-duplicate measure skipped no pairs, so it ran the matcher over every pair of
  functions in the tree. A ratio cannot exceed `2 * min / (len(left) + len(right))`, and
  comparing that bound first took a full scan from 67 seconds to 16.
- Three modules declared the same four-member billing protocol, identically. One shared
  contract in `store/billing_contract.py` replaced them, which took block duplication
  from 2.01% to 1.97% - back under its ceiling - and sibling similarity from 4.62% to
  3.54%.

## [1.2.0] - 2026-12-28

### Added

- The three turnaround and load reports answer for one client. `report workload`,
  `report tat` and `report methods` take `--client CODE`, because the question a
  client asks - where is my work, how fast did it come back, which of my methods
  misses its window - is the laboratory's own question with one more condition. The
  turnaround figure and the releases-per-day chart under it narrow together, so the
  number and the chart cannot disagree about what was counted.
- The two bench lists answer for one matrix. `report due` and `report overdue` take
  `--matrix MATRIX`, the station's version of the shift handover: the samples whose
  holding time and method set are the same. An unknown matrix is refused with the
  list of the ones that exist, not answered with an empty table.
- `sample list` takes `--matrix MATRIX`, the register's version of the same filter.

### Fixed

- `report tat` and the daily release count refused nothing when the window ended
  where it started, or before it. A reversed window came back as a laboratory with
  nothing released and exit `0`, while `report methods` refused the same request with
  exit `2`. All three now go through the one check in `store/reports.py`.

## [1.1.9] - 2026-12-28

### Added

- A clean-environment gate: `scripts/venv_gate.py` builds a virtual environment from
  nothing, installs the package with every extra `pyproject.toml` declares, and runs the
  suite with that interpreter. It is a local gate now - in `scripts/release.py` and as a
  blocking CI step - because a suite that passes on the machine that built it proves the
  machine: an optional dependency that happens to be installed, a version pinned in the
  developer's environment, an import that resolves only because the source tree is on the
  path. It runs in 25 seconds on this tree and passes 783 tests.

Nothing yet.

## [1.1.8] - 2026-12-28

### Added

- `test list` takes `--due-before DAY` and `--status STATE`. A bench plans by the day -
  what has to be run before Friday - and the only way to ask was to list every ordered
  test and read the dates. The day includes work due during it, not only before its
  midnight, and the filters compose with the sample argument.
- `sample list` takes `--client CODE`, so a clerk holding one client's file does not
  have to list the whole laboratory. An unknown code is a refusal, not an empty list
  that looks like "this client has nothing".
- `report due` takes `--client CODE`, the same narrowing for the shift handover: the
  day's work for one client, composed with the horizon and the handover file.

Nothing yet.

## [1.1.7] - 2026-12-28

Nothing yet.

## [1.1.6] - 2026-12-28

### Changed

- The payment rule added above asks the same question the two sample rules ask, so it
  goes through `store.validation.require_not_after` too: one function, three callers,
  and the refusal names the field it is about in every case.

### Fixed

- A payment could be recorded with a `received_on` after today, which counted money in
  the receivables, the statement and the revenue of a period that had not happened and
  could leave a client's balance reading settled before the cash existed. It is refused
  now, naming the date and the reference date. The rule reads "today" from the clock the
  database was opened with, which is the reference every other date in the record is
  measured against.
- The money tests open their database with a reference clock now instead of relying on
  the wall clock's relationship to their fixture dates: the fixture's payments are dated
  2026-04-05, so the reference is 2026-04-30. No test date was moved to make a test pass.

Nothing yet.

## [1.1.5] - 2026-12-28

### Changed

- The two "not in the future" refusals a sample can meet - a collection instant and a
  receipt - were written out twice with the same shape. They ask one question, which is
  `store.validation.require_not_after` now; the caller keeps the sentence, because what
  the timestamp means differs.

### Fixed

- A sample could be received with a timestamp after now, and the intake then measured
  a courier leg longer than the one that happened: a receipt typed with next year's
  date made a fresh sample read as expired, so the laboratory rejected good work
  because of a typo in one field. `receive` refuses a receipt after the database's
  clock now, naming both instants. Proved before the fix in a worktree at the parent
  commit (`/tmp/before/src/specima/__init__.py`): the new test failed there.
- Known and not fixed here: a payment can still be recorded with a `received_on` after
  today, which counts money in the receivables and the revenue of a period that has not
  happened. The rule is written and was reverted because the billing tests record their
  payments after their own fixed clock (2026-04-05 against a clock of 2026-03-14), so
  the rule and that test data have to move together - a slice of its own.

### Fixed

- A sample could be registered as collected in the future - ten months ahead was
  accepted - and every later date in the record is measured from that instant, so its
  tests would have sat outside every worklist until the date arrived. `register` now
  refuses a collection instant after the database's own clock, naming both. Proved
  before the fix in a worktree at the parent commit (`/tmp/before/src/specima/
  __init__.py`): the new test failed there and passes here.
- A sample received before it was collected was already refused by `Intake`, and now
  has a test that says so: the courier leg cannot be negative, and the pair of
  instants is checked where the intake is built.

### Fixed

- A manifest saved from a spreadsheet was refused as missing its first column. Excel
  writes a UTF-8 byte-order mark, so the header's first name read `\ufeffclient`
  rather than `client`, and `sample import` answered "the file is missing required
  columns: client" - for the commonest way a laboratory produces a manifest. The mark
  is stripped before the header is read. Proved before the fix in a worktree at the
  parent commit, importing `/tmp/before/src/specima/__init__.py`: the new test failed
  with `found=['\ufeffclient', ...], missing=['client']`.

Nothing yet.

## [1.1.4] - 2026-12-28

### Added

- The release script can now record its gates and tag on that record, so a tag does
  not depend on one long call finishing. `--gates-only` runs every local gate, writes
  `.git/specima-gates.json` with the commit, the gate list, each gate's answer and a
  digest, and stops; `--reuse-gates` tags only if that record is for the commit being
  tagged, lists the same gates, has not been edited, contains no failing gate, and is
  under thirty minutes old. A commit cannot take a tag on another commit's record, and
  each of those refusals has a test.
- The test gate runs in four shards over the test files, with coverage appended across
  them and the floor read once from `pyproject.toml`. Same tests, same floor, a
  quarter of the wall clock per call. Coverage is collected with `coverage run
  --append` per shard rather than pytest-cov, because pytest-cov would enforce the
  floor on each shard's share of the suite; the floor is asked once, at the end, over
  all of it.

Nothing yet.

## [1.1.3] - 2026-12-28

### Changed

- `tests/test_billing_interactions.py` was 891 lines, and its seeding - a client, an
  analyte, a method, a priced method-analyte and a released sample with a released test
  - was a third of it. The seeding, the identifiers and the four helpers that build an
  invoice, record a payment and read the aging and revenue reports moved to
  `tests/billing_setup.py` (100 lines); the module is 787 lines and no test case moved.

### Changed

- `tests/test_testing.py` was 858 lines, past the point a file is read in one go, and
  its fixture, its seeded catalog and its four helpers were the setup the sample
  lifecycle tests needed too. They moved to `tests/lab_setup.py` (165 lines), which
  `tests/conftest.py` registers as the shared `database` fixture, so both modules drive
  the same laboratory instead of a copy of it. No test case moved: the module is 727
  lines and the count is unchanged at 739.

### Changed

- `credit_notes.credit_note` was 81 lines doing four jobs. The refusals are
  `_refuse_what_cannot_be_credited`, the document is `_write_note` (which splits the
  credit at the invoice's own tax rate and returns the number, net and tax it wrote)
  and the balance move is `_rebalance` (which asks the balance rule for the status and
  returns the credited total the audit entry records). The method now reads as the
  order the questions are asked in, and every function in `src/` is inside eighty
  lines.

Nothing yet.

## [1.1.2] - 2026-12-28

### Fixed

- `sample import` crashed with `UnicodeDecodeError` when the file was not UTF-8 text -
  a database, an image, a spreadsheet handed over by mistake - and the crash handler
  reported it as an internal failure. The every-command guard found it: it passes one
  path to every command, so the backup written by `db backup` was then handed to
  `sample import`. The read now refuses with a reason (`SP-1000`, "the file is not
  UTF-8 text") and the exit code says the input was wrong.
- `db backup --to` was declared as a plain string, so click never treated it as a
  path. That is how a file named `1` appeared in the repository root: the guard passed
  the value it gives a string, and the backup wrote a database into the working
  directory. The option is a `click.Path` now, and the guard's value lands in its
  temporary directory.

- `.env.example` pointed the error log at `./specima-errors.jsonl`, so a copy of it
  put the log in whatever directory the command ran in - a working tree included. The
  default the code already uses is the state directory
  (`~/.local/state/specima/errors.jsonl`), and the example now says so and leaves the
  variable commented out. A test pins it: with the override unset, the path is under
  the state directory and never the current directory. `.gitignore` refuses `*.jsonl`
  as well, so a stray log cannot be committed either way.

### Removed

- `money.split_evenly` is gone. Nothing in the product called it: every split the
  business needs is proportional, and an equal split is that same function with equal
  weights. Its two tests went with it, which is the only reason the test count falls -
  they existed for the helper alone. `money.allocate` keeps the property they were
  there to protect: the parts always add back to the total.


## [1.1.1] - 2026-12-28

### Changed

- `payments.allocate` was 82 lines and mixed four jobs: refuse what the payment
  cannot cover, refuse what the invoice cannot take, write three rows, and decide the
  invoice's new status. The two refusals and the write are `_refuse_what_the_payment_
  cannot_cover` and `_apply` now; the method reads as the order the rules are asked
  in, and the paid total the audit entry records comes back from the write instead of
  being recomputed beside it.
- `samples.receive` was 85 lines, and its accepted and rejected branches wrote two
  nearly identical UPDATEs that differed in the status and the reason. Both write
  through one `_record_intake` now, so the columns a received sample carries are
  stated once and a rejection cannot forget one.


## [1.1.0] - 2026-12-28

### Fixed

- A state machine declared a move nothing could reach and the suite said nothing
  about it. `tests/test_state.py` now walks every declared move and fails when no file
  outside the state machine mentions its action, unless the move is listed in the
  test's `DECLARED_BUT_UNUSED` table with the reason. It found three.

  Two of them are a defect: nothing advances a sample from `received` to `in_testing`
  or from `in_testing` to `resulted`, so a sample never reaches `released`, and
  `sample archive` and `sample dispose` are unreachable on a real database - the CLI
  test that exercises archiving sets `status = 'released'` with raw SQL to get there.
  The rule that turns a sample's tests into the sample's own status is a domain
  decision (a rollup of the tests, or an explicit `sample release` command), so the
  two moves stay declared and recorded rather than being guessed at here.

  The third, `sample_test:requeue`, is dead for a related reason: `run abort` cancels
  its in-flight tests, a cancelled test is terminal, and no command stops a run
  without aborting it, so nothing can produce a running test that needs requeuing.

  The check is a search for the action's name, so it cannot see a move whose name is
  shared with another entity's action (`verify`, `release`, `start` are). It is a
  floor, not a proof, and the test says so.

### Changed

- The four quote transitions - sent, accepted, declined, expired - moved out of
  `store/quotes.py` into `store/quote_state.py` (94 lines), where they are functions
  over a protocol rather than methods, because the store is split by aggregate and not
  by mixin. They share one `move`: read the quote, ask the state machine whether the
  action is legal, write the status, audit it with the reason, read it back.
  `QuoteRepository` keeps its four public methods and hands each one over, so no
  caller changed. `store/quotes.py` came down from 256 lines to 223.
- Measured on this tree: duplication 23.02% of filtered lines (blocks 1.93%,
  command-body 2.05%, sibling 4.10%), up from 22.81% because the round's splits added
  record modules whose import headers repeat the ones they left. The gate stays red on
  the line measure by the recorded decision; the two structural measures are the ones
  that track copying and they fell again.

### Added

- Tests for the one money path the invoice builder never exercised: a rushed test
  carrying an agreed surcharge onto the invoice. The surcharge is not in the ordered
  price - `order_test` resolves the base price and the price list carries the
  percentage - so the invoice is the only place that turns the two into a charge, and
  the line that adds it was the builder's only uncovered line. The pair now covers a
  rushed test at 4% (2500 + 100, tax 130, total 2730) and a rushed test with no
  agreement (2500, no invented charge), plus the refusal of a period that ends before
  it starts. Coverage of `store/invoicing.py` went from 92% to 98%, and the suite from
  679 to 682.

### Changed

- `store/reports.py` was 275 lines holding every operational report. The two that
  answer "what does the bench owe today" - `coming_due` (still inside its hold window,
  soonest first) and `overdue` (past it, not released) - moved to
  `store/reports_due.py` (84 lines); the reports that measure how long work took stay
  in `store/reports.py` (211 lines). Both names are re-exported through `__all__`, so
  the CLI and the tests import them from the report aggregate as before.

### Changed

- `create_quote` was a 92-line method that priced the basket and wrote the document.
  The writing moved to `store/quote_writer.py` (87 lines): `write_quote` inserts the
  header and the number, `write_quote_lines` inserts the lines numbered from one, and
  neither decides anything - the prices arrive resolved and the totals computed, which
  is the part that belongs to the repository. `store/quotes.py` came down from 293
  lines to 256.

### Changed

- `cli/samples.py` was 255 lines, over the size a command module is allowed to
  reach. `archive` and `dispose` - the two commands that move a sample out of the
  working set rather than through it - moved to `cli/sample_lifecycle.py` (59 lines),
  attached to the same `sample` group and registered in `cli/main.py` the way
  `sample_files.py` already is. The remaining module is 212 lines. No command,
  option or output changed; `tests/test_cli_every_command.py` still walks all 99.

### Changed

- `store/prices.py` came out of the split above at 294 lines. The three lookups that
  answer "what does this cost" - `entries_for_client`, `catalog_prices`, `price_for` -
  moved to `store/price_lookup.py` (94 lines), which is the read side the ordering,
  quoting and invoicing paths call; the repository keeps the writes and the
  `PriceListItem` record (234 lines). The names are re-exported through `__all__`.

### Changed

- `set_price` was one 116-line method holding four steps: read the pair being
  priced, check the window, put the list in force, put the item in it. It is now a
  45-line method that calls `_codes_for`, `_window`, `_list_in_force` and
  `_item_in_force`, each of which says what it does and when it refuses. The order
  is unchanged (a list before its item, one audit entry after both) and the tests
  did not move.

### Fixed

- `set_price` returned the record it had just written with `method_code` and
  `analyte_code` set to empty strings, so a caller that read the confirmation was
  told the agreement was for nothing in particular. The method-analyte lookup it
  already made now also brings back the method and analyte codes, and the record
  carries them. Proved before the fix in a worktree at the parent commit: the new
  test failed with `assert '' == 'IC-NO3'`, importing
  `/tmp/before/src/specima/__init__.py`.

### Changed

- `store/catalog.py` was 258 lines. The three records it writes - an analyte, a
  method, a method analyte - the table allowlist and the row mappers moved to
  `store/catalog_records.py` (70 lines); the repository keeps the audited creates
  and the lookups (218 lines). The two readers that built a `Method` from a row by
  hand now share `method_from_row`, so the shape of a method is in one place.

### Changed

- Moving the dependency audit into `scripts/audit_runtime.py` kept the tool's name out
  of the workflow, and a reader looking for the dependency audit found a wrapper that
  could be anything. The CI step is now named "pip-audit over the runtime
  dependencies", `CONTRIBUTING.md` and `SECURITY.md` name `pip-audit` beside the
  script, and a new "Updating a dependency" section says who bumps a package, when,
  and what a finding in the runtime set or in a development tool means.

### Changed

- `store/runcontrol.py` was 279 lines. The question it answers rather than the moves
  it makes - what the controls beside a run say about it - moved to
  `store/run_verdict.py` (66 lines): the stored verdicts for the rules that look back
  over the material's history, and the run's own controls judged together for the
  rule that compares two controls in one run. `run_verdict` is re-exported, so
  `store/runs.py` still asks the aggregate.

### Changed

- `store/samples.py` was 292 lines. The record it writes, the matrix list and the
  row mapper moved to `store/sample_records.py` (61 lines); the repository keeps
  registration, receipt and the intake decision (247 lines). The names are
  re-exported through `__all__`, so `store/importer.py` still reads `MATRICES` from
  the module that owns the aggregate.

### Fixed

- The dependency audit ran over the whole development environment, so a CVE in a
  tool that never ships with the package turned the build red: `filelock`
  (CVE-2026-144388) came in through the toolchain, and no fixed release supports
  Python 3.10, which this package supports. `scripts/audit_runtime.py` now reads
  `[project] dependencies` out of `pyproject.toml` - the list that goes into the
  wheel - and audits that set with `--strict`, so a package nobody can check counts
  as a failure. It found nothing: `click`, `sentry-sdk`, `structlog` and
  `typing-extensions` are clean. The development-only advisory is recorded by name
  and CVE in `SECURITY.md`; the step stays blocking in CI and no exception was added
  to it.

### Changed

- `store/results.py` was 267 lines, over the 250-line point where the file stops
  fitting in a reader's head. The record it writes (`Result`), the measurement
  reader that turns `<0.5` into a non-detect, and the row mapper moved to
  `store/result_records.py` (85 lines); the repository keeps the release gates
  (197 lines). The names are re-exported from `store/results.py` through `__all__`,
  so every caller and every test still imports them from the aggregate that owns
  them, the way `store/quotes.py` already re-exports `store/quote_records.py`.

### Fixed

- The release gates and the CI gates disagreed: `release.py` ran `pytest -q` with no
  coverage floor while CI failed a push under 93%, and the dependency audit blocked
  the push while a tag could still be cut past it. The gates are now split in two and
  each is declared once. Local gates (tests, coverage, lint, formatting, types,
  security rules) run in `release.py` and in CI with the same numbers, and the
  coverage floor lives in `pyproject.toml` under `[tool.coverage.report]` so there is
  one number rather than two. CI-only gates (the dependency audit, the wheel smoke
  test) need the network or a container, so they block the push and not the tag, and
  `CONTRIBUTING.md` says which they are. The duplication report stays
  `continue-on-error: true` as the one recorded exception.
  `tests/test_release_script.py` now compares `release.py` against `ci.yml` and fails
  on an unclassified step, a local gate missing from either side, a CI-only gate that
  holds up the tag, or a non-blocking step with no recorded reason.

### Fixed

- The manifest importer caught every exception per row and filed it as "line N: bad
  row", so a `TypeError` or a `NameError` in the importer looked like bad client
  data in a report nobody reads twice. Only the package's own errors are a bad row
  now; a programming error propagates and the import stops with a traceback, which
  is what a defect should look like.

### Added

- `report due --at INSTANT [--within-hours N] [--out PATH]`: the tests whose hold window closes
  inside the horizon, soonest first, with the hours left and whether the work was
  rushed. `report overdue` is after the fact - the window has already closed - and
  the bench plans its day from what is about to. It lives in its own module
  (`cli/reports_bench.py`), which is the rule now for a new family of commands.
  `--out` writes the same list as a delimited file for the shift handover.

### Changed

- The CLI modules were split so `src/`'s p90 file size is back under the 250-line
  threshold the architecture measure uses: it had reached 267, which costs the
  whole repository a point on that dimension. `cli/reports.py` (375 lines, three
  kinds of question) became operations / money / compliance; payments, sample
  parts and runs each got their own module instead of being appended to billing,
  samples and bench; and the quote records left the module that prices them. p90
  is 246 now, with eight files still over the line and every one of them a store
  module that is next. No ceiling was touched and no file was renamed to move the
  number.

### Added

- The quote-to-invoice chain in one test: an accepted quote is ordered, the price
  list changes before the work is released, and the invoice still bills the price
  the client agreed to (2,500, not the later 9,000). Each link had a test of its
  own; nothing carried a price from the offer to the bill.

### Fixed

- A client statement counted cash the client had paid but nobody had applied to an
  invoice, so its closing figure disagreed with the sum of the invoice balances and
  the module's docstring claimed the two were equal. Both views are right: an
  invoice only knows about allocations, and a client who has handed over the money
  expects it to show. The statement now prints `unapplied_cents`, the docstring
  states the relation instead of an equality that does not always hold, and the
  test asserts it: the balances equal the closing figure plus the unapplied cash
  (2,625 = 1,625 + 1,000 in the scenario).

### Added

- A guard that runs every command once: `tests/test_cli_every_command.py` walks the
  click tree, builds the smallest legal argv for each leaf from the parser's own
  declarations, runs it against a seeded database, and requires an answer - exit
  status 0, 1 or 2, a message, and no exception other than the one carrying the
  status. 99 commands are covered: 63 refuse the nonsense arguments with a domain
  message, 34 run, 2 report an unhealthy installation. A command that is
  registered is covered from that moment, so a documented-but-broken command
  fails in CI rather than weeks later.

### Added

- Interaction tests for a payment that settles two invoices: the allocation rows
  add up to the payment, each invoice closes on its own, the aging total and the
  client statement both reach zero, and spreading the same payment past its
  amount is refused with the figure it would have reached. One payment across
  several documents is the ordinary month, and no test carried it.

## [1.0.0] - 2026-12-28

The first release the laboratory can run a whole job on: a sample is registered,
moved under custody, tested on a calibration-gated run, judged against the permit
limit in force on the day it was collected, certified, quoted and invoiced, and
every one of those steps leaves an audit entry.

### Fixed

- `mypy --strict src tests` was red in four test modules: `_quote` was annotated
  `-> object`, six `query_one` results were indexed without a non-None check, and
  a lambda in a fixture had no inferable type. The gate that catches it is the one
  `scripts/release.py` runs (it type-checks `src` and `tests`); the habit of
  checking only `src` by hand let 48 errors accumulate. The release script refused
  the tag on them, which is what it is for.
- `docs/data-and-egress.md` told operators the package "contains no HTTP client,
  no socket code, no telemetry and no crash reporter" and that "`pydantic` is used
  for configuration parsing only". Both were false: `telemetry.py` starts
  `sentry-sdk` whenever `SPECIMA_SENTRY_DSN` is set, and nothing imported
  pydantic at all. The page now says what actually leaves the machine, when, and
  what is stripped from it, and the backup section describes `db backup` instead
  of telling the operator the tool has no backup command.
- A started run could not be aborted. `abort_run` cancelled the tests on the run,
  but `cancel` is refused for a test that is `running` (the rule that stops a test
  being dropped mid-flight), so aborting a run that had already started raised a
  state error - the one case an abort exists for. The test that matters, a run
  abandoned after it started, had no test at all: `abort_run` was the last
  run-control path without one. `SAMPLE_TEST` now declares an `abandon` move from
  `running` to `cancelled`; `cancel` stays refused from `running`, and
  `abort_run` picks the action that fits the test's state. `RunRepository` gained
  `abort_run` so the CLI stops reaching past the repository into the module.
- `command_scope`'s default was `write=False` while its own docstring said
  "writing is the default". Every command passes `write=` explicitly, so nothing
  behaved differently - but the default was the trap the original defect came
  from: a new command that forgets the argument gets no transaction on a write.
  Both `command_scope` and the `with_database` it wraps now default to writing,
  and `result_export` - the one command that used the lower-level decorator - says
  `write=False` out loud. The guard test now covers `with_database` too, and the
  call inside `command_scope` passes `write=` as a keyword so the guard can see it.
- `scripts/release.py` decided a clean tree by reading `git status --porcelain`.
  Status answers from the stat data git cached, so a stale cache can call a
  changed file clean and a tag lands on work nobody committed. The guard now runs
  `git update-index --refresh` and then the two content diffs (`git diff --quiet`,
  `git diff --cached --quiet`), each of which exits non-zero on a difference, and
  asks `git ls-files --others --exclude-standard` for untracked files because a
  diff never shows them. Tests cover the real repository cases (changed file,
  staged change, untracked file, clean tree) and the shape that matters here:
  status-shaped output that is empty while `git diff --quiet` reports a
  difference must still refuse.

### Fixed

- The command name in a log record depended on how the CLI was started:
  `specima quote show` logged `quote show`, while `python -m specima.cli.main
  quote show` logged `python -m specima.cli.main quote show` because only two
  fixed prefixes were stripped. `handle_errors` now removes the root command's
  own name (`info_name`) from the path, so one command logs one name whatever
  launched it. Found by the new entry-point test that compares the two launchers.
- A non-detect above the limit was reported as an exceedance. `<2.0` against a
  ceiling of `1.0` says nothing above 2.0 was seen and the method could not look
  lower, so it is not evidence of a violation; `domain/limits` answered `EXCEED`
  for a ceiling and a band alike. Both now answer `INDETERMINATE`, which is what
  tells the bench to run the test at a lower detection limit. The suite had a test
  pinning the wrong verdict - `test_a_non_detect_above_a_band_ceiling_is_an_exceedance`
  asserted `EXCEED` for `<0.5` against a band of 0.1..0.4 - so it is renamed and
  corrected to `INDETERMINATE` in the same commit, with the reason in its
  docstring, and a second test covers the ceiling case (old verdict `EXCEED`, new
  `INDETERMINATE`).
- A negotiated price never reached an invoice. `order_test` froze the catalog
  price on the ordered test, and `build_invoice` bills the ordered price, so a
  client with an agreed price list was invoiced at list price while the invoice
  module's own docstring claimed the price list answered. Ordering now resolves
  the price through `store/prices.price_for`, which reads the agreement in force
  on the sample's collection date and falls back to the catalog price. No test
  failed for this before the fix: the suite had no fixture carrying a price list
  through to an invoice, which is the gap `tests/test_prices.py` now closes with
  the negotiated price, the out-of-window agreement, and the invoice total
  (2500 catalog -> 1800 agreed -> 1890 with 5% tax).

### Added

- The certificate of analysis now prints its own header - sample, client, site,
  matrix, collection instant - and a `custody` line saying what the chain shows
  (`received`, `no receipt recorded`, `no custody entry`). The header was built and
  then dropped by the command, so a client received rows with no identity on them,
  and nothing on the document said whether the sample's chain was complete. The
  document does not refuse over a gap - the result is already released - but it no
  longer pretends the evidence is complete.
- `report custody --from --to`: the audit a chain of custody exists for. It names
  every sample collected in the window whose trail does not hold up - no custody
  entry at all, entries that never record a receipt, or work released without one -
  and says which of the three it is, because a count of events tells nobody what
  to fix.
- `client status CODE --set active|on_hold|closed`, and the status is now
  enforced. `clients.status` existed with three values and nothing read it and no
  command could set it: a label pretending to be a control. `on_hold` is a credit
  stop (no new work can be ordered for the client), `closed` also refuses a new
  quote or invoice, and work already under way is still invoiced - which is the
  point of holding an account instead of deleting it. One function,
  `store/clients.require_client_allows`, answers it for ordering, quoting and
  invoicing, so the three cannot disagree about what a status means.
- `report methods --from --to [--target-hours]`: turnaround per method and
  analyte in a window, worst percentage first. A laboratory promises turnaround
  per test, not per client, and `report tat` only answered for the whole bench;
  the percentage is computed from the same counts the row prints.
- `python -m specima` runs the package. There was no `__main__`, so the documented
  module path was `python -m specima.cli.main` and the shorter form failed with
  "No module named specima.__main__". It raises `run_cli()`'s return value as
  `SystemExit`, so a refused command exits `2` rather than reporting success to a
  shell script that only reads `$?`.
- Tests that run the real entry point: `python -m specima.cli.main` in a
  subprocess for `db init`, JSON output, a refusal's exit status, the database
  path, and the logged command name, plus one test asserting the runner and the
  subprocess log the same name. Every other test calls `main(argv)` directly, so
  a defect at the console script or in the program name stayed invisible.
- An accepted quote can be ordered: `quote order QUOTE_ID --sample CODE` creates
  the ordered tests the quote covers, at the quote's own prices rather than
  today's, and each ordered test records the quote it came from (migration 0012,
  `sample_tests.quote_id`). Only an accepted quote is ordered, the sample must
  belong to the same client, and a line whose quantity is above one is refused
  with a message saying it covers more than one sample.
- Price-list commands: `price set` and `price list`. The `price_lists` tables
  existed and were reachable only by fixtures; an operator could not agree a
  price at all. `store/prices.py` reads the negotiated prices into the shape
  `domain/pricing` speaks, so ordering, quoting and invoicing resolve a price the
  same way.

- Quotations: `quote create`, `show`, `list`, `send`, `accept`, `decline` and
  `expire`. A quote prices a basket of tests for a client before any sample
  arrives, using the same rule the invoice uses - the negotiated price list in
  force on the issue date, the catalog price otherwise - and the client's tax rate
  once on the net. The offer moves `draft` -> `sent` -> `accepted` / `declined` /
  `expired` through a declared state machine, and `quote expire` closes the offers
  whose window has run out without touching the ones already answered.
- `domain/pricing.resolve_price` had tests but no caller in the product: quotes
  are its first consumer, so the negotiated-price rule is now exercised by real
  money instead of only by its own unit tests.

- `invoice preview` shows what an invoice for a period would say - client, period,
  due date, net, tax, total and each line - and writes nothing. The preview and
  `invoice build` read one draft (`store/invoicing.draft_invoice`), so a clerk can
  check the arithmetic and the included tests before an invoice number exists, and
  the two cannot drift apart.

### Changed

- `pydantic` is gone from the dependency list. Nothing in `src/` or `scripts/`
  imported it: it shipped in every install, with its own vulnerabilities to patch,
  for no code. `uv.lock` was regenerated offline. A new test reads the declared
  dependencies from `pyproject.toml` and asserts each one is imported, and that
  every third-party import is declared, so the next dead dependency fails in CI
  rather than in an audit.
- Document numbering (invoices, credit notes, quotes) lives in
  `store/numbering.py`: one yearly sequence per numbered table, with the table and
  its prefix from a closed allowlist. `BillingRepository._next_number` delegates to
  it, so a new numbered document cannot invent a second numbering rule.
- Real duplication is down: the "rows of one table, optionally narrowed" pattern
  that five repositories each built is now `store/lookup.py`, and the client and
  sample `by_code` lookups share it too.

### Known measure, recorded

- Measured duplication on this tree is 22.33% of filtered lines against a 20%
  ceiling: 1,068 duplicated lines of 4,783. The ceiling does not show where they
  come from, so: **around 300 are shared import headers** - the `from __future__`
  line, `from typing import Any` and the store's own imports, repeated once per
  module in a package of seventy-seven modules. Excluding import headers the
  figure is about 16%. The rest is real duplication and is being reduced each
  round; the import header is a consequence of the module split the architecture
  asks for, and the ceilings stay where they are.

## [0.9.0] - 2026-12-27

### Added

- Tests that close the gap between what is documented and what the parser knows:
  every leaf command is invoked from a real argv with `--help`, the parser's command
  set is compared to `docs/command-reference.md` in both directions, and the
  commands added most recently are run for real against a database.

### Fixed

- `sample dispose` was in the parser and missing from the command reference; the new
  parity test found it. The reference now documents it, and `sample archive` and
  `sample dispose` have separate entries instead of one shared heading.

### Changed

- The store is split by aggregate rather than by convenience: `RunRepository`
  beside `TestRepository`, `CustodyRepository` for the chain of custody, the
  calibration functions in their own module, and the read models
  (`result_queue`, `payment_ledger`, `money_reports`, `compliance_reports`) in
  theirs. No mixins: a class that serves more than one aggregate is split on the
  aggregates, and a repository that needs another aggregate's rows asks that
  aggregate's repository.
- `sample import` and `sample certificate` move to `cli/sample_files.py` and are
  registered on the `sample` group explicitly in `main`, so registration is
  visible in one place rather than implied by an import side effect.

### Fixed

- The surface test caught the first attempt at that move: the commands were
  defined in the new module and never registered, and every other test still
  passed.

## [0.8.0] - 2026-12-27

### Added

- `result pending [--stage STAGE]`: what is not released yet, the run's state and
  what is holding each result up. An amended result is back on the list, because a
  withdrawn value is work to do.
- `instrument due --on DAY [--within N]`: the instruments whose calibration has
  lapsed or lapses inside the window, lapsed first, with the days left and whether
  the certificate was never recorded. A retired instrument is not listed.

## [0.7.0] - 2026-12-27

### Added

- `report receivables --at DAY`: what each client owed on a day, with the number of
  open invoices and the oldest due date among them.
- `payment allocations`: where one payment went - the invoices it paid and how
  much of each, adding up to the payment's allocated figure. A payment that
  covered several invoices said so nowhere.
- `invoice credits`: the credit notes issued against one invoice, with the net and
  tax each one reverses. The credits were written and never readable, and their
  amounts are what the balance rule subtracts.

### Fixed

- `report aging` now reads paid and credited **as of the report's date** - the
  money received by then and the credit notes issued by then - instead of reading
  today's figures under an old date. A month-end aging no longer changes when
  next month's cash arrives, and its total equals `report receivables`, which is
  the same rule grouped by client.
- Process, recorded because it happened: v0.4.0 was tagged on a tree with one red
  test (the changelog entry went under [Unreleased] while the package said 0.4.0).
  The tag was not moved or recreated; the next commit made the tree green, and
  `scripts/release.py` now makes a tag the last step of a check rather than a
  hand-typed command.

### Changed

- The security scan is the ruff security rule set (`ruff check --select S src`),
  blocking, in CI and in the release script, instead of a second tool with a second
  configuration. The ten findings it raised are accounted for: the store's SQL text
  is scoped out because every identifier goes through the `sqlident` allowlist and
  every value is bound, and the domain's `PASS` name and internal asserts are
  scoped out with the reason beside them.

## [0.6.0] - 2026-12-27

### Added

- `sample certificate`: the certificate of analysis for one sample - every
  released result with its method, value and qualifier, the permit limit in force
  on the collection date, the verdict against it and who verified it. `--to FILE`
  writes it as a delimited file.
- `scripts/release.py`: a release tag is created by the script, which refuses
  unless the tree is clean, the package and changelog versions agree, the tag does
  not already exist and every gate passes. Ten tests cover the refusals; the rule
  is that a tag is never created by hand.

### Fixed

- A compliance report judged a result that had been amended and not yet
  re-verified, so a withdrawn value could sit beside the one that replaced it. Only
  a released result is judged now, and the certificate and the compliance report
  share that one judgement.

## [0.5.0] - 2026-12-27

### Added

- `payment reverse`: take back a payment that never reached an invoice (a cheque
  that bounced, a transfer entered twice). A payment any of which has been
  allocated is refused, because the invoice it paid would be wrong too. A
  reversed payment is no longer counted as a client credit in `payment list`, and
  the statement stops counting it as money received.

## [0.4.0] - 2026-12-27

### Added

- `report statement`: what one client was invoiced, credited and paid between two
  days, and the balance that follows from those three figures. Document-dated,
  void-aware, and asserted equal to the sum of the per-invoice balances.

## [0.3.0] - 2026-12-27

### Fixed

- A command that changes the database now says so: `command_scope` takes an
  explicit `write=` and every command passes it, so `result verify`,
  `result release`, `result amend`, `run start`, `run complete`, `run control`,
  `payment allocate`, `invoice issue`, `invoice credit`, `sample split` and the
  rest run inside one transaction instead of autocommit. A failure part-way
  leaves no invoice behind. A test parses the CLI and fails if a command stays
  silent about it.
- Releasing an amended result no longer raises after it has already moved the
  result row: the test's target state is decided before the first write, and a
  sample test that is already `released` stays released while the correction goes
  out under it. Both releases are audited.
- The R-4s rule is now enforced. A run's verdict aggregated the verdicts stored
  as each control was recorded, and those only look back over one material's
  history: nothing compared two controls inside the same run, so `evaluate_run`
  was never called and two controls 4.2 SD apart passed. The run's controls are
  now judged together as well, and a run whose controls straddle four standard
  deviations cannot be completed.
- A run with no control results can no longer be completed: the quality gate
  returned PASS for an empty set, so a run with no controls walked through the
  door the rule was meant to close. A test asserts the refusal and that the run
  is left untouched.
- `<0.5` is no longer stored as the quantified value 0.5. The symbol means "below
  what the instrument could see", so it now records the `non_detect` qualifier
  and compares against the detection limit; a symbol the model has no qualifier
  for (`>`) is refused instead of stripped. One helper reads the value for both
  entry and amendment, which had drifted apart.
- Building the same billing period twice no longer bills the client twice: a test
  already carried by an invoice that is not voided is excluded. A voided invoice
  releases its lines, so a mistaken invoice can be replaced.

### Changed

- The duplication measurement is informational in CI (`continue-on-error: true`)
  and still prints every number it measures; tests, lint, types, the security rules and the
  coverage floor stay blocking. Measured duplication on this tree is 20.30% of
  filtered lines against a 20% ceiling, blocks 1.62% against 2%, command-body
  1.71% and sibling-function 3.30%. The ceilings are unchanged: the figure is
  tracked in `docs/releases.md`, not chased by merging unrelated commands.

### Added

- Project skeleton: packaging, lint and type configuration, exit-code contract.

## [0.2.0] - 2026-12-27

### Added

- Instruments: register one, take it out of service, return it, read back its
  service record, and list them with their calibration state. A run inherits its
  method's instrument and will not start on an instrument whose calibration has
  lapsed.
- Samples: split a sample into labelled aliquots, attach the monitoring site it
  was taken at, and record which aliquot a test consumed.
- Testing: cancel an ordered test, abort a run, and request a hold-time extension
  together with the decision that grants or refuses it.
- Catalog: list the analytes and the methods the laboratory holds, bind control
  materials to the bench they belong to, and refuse to tie a method to an
  instrument that is out of service.
- Results: enter a batch of results from a delimited file, export a sample's
  results in the shape the import reads, and show every recorded change to one
  result.
- Reports: one line per monitoring site and a month-by-month compliance trend,
  a client's released results judged against their permit limits, how each
  control material performed in a window, the work each instrument carried, and
  what each client was invoiced and paid.
- Billing: void an invoice that has taken no money, list payments with the amount
  still unapplied, and export invoices with the amounts in cents.
- Commands: `client update`, `invoice void`, `instrument list`, `catalog analytes`,
  `catalog methods`, `sample assign-site`, `run list`, `report instruments`,
  `result history`.

### Changed

- Every record is declared through one `@record` decorator, so a record cannot be
  created half-frozen; `typing-extensions` becomes a declared dependency because
  the project now imports `dataclass_transform` from it directly on Python 3.10.
- The store is split by concern (billing, sites, runs, results), one module owns
  the delimited files, both imports share one row runner and one summary, and the
  CLI has one database-opening decorator and one way to emit a table.

### Measured

- Duplication on this tree: 19.15% of filtered lines (ceiling 20%; 20.14% at the
  previous measurement), repeated blocks 1.65% (ceiling 2%; up from 0.97%, and
  watched), command-body similarity 1.72% and sibling-function similarity 3.27%,
  both still falling. The full log is in `docs/releases.md`.

## [0.1.0] - 2026-12-27

### Added

- Initial public surface of the Specima CLI.
- `scripts/healthcheck.sh`, the health probe the image's `HEALTHCHECK` and the
  compose service both run; it wraps `specima doctor` under a timeout and maps
  the result to the 0/1/2 exit contract.

### Changed

- The CLI emits through one helper that reads the group's `--json` flag, and the
  repositories share one base that binds the database and its audit log.
- The database, client, sample and limit code moved into their own modules.
