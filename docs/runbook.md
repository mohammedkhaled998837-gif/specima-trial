# Runbook

## A control fails

1. `specima run show <run>` prints the controls and the rule that fired.
2. The run cannot be released while the verdict is `fail`. Re-run the batch with
   fresh controls; the original run is kept and stays `aborted` or `completed`
   with a failing verdict, so the record shows what happened.
3. If the failure repeats, the instrument needs recalibration or the control
   material has expired; check `instruments.calibration_due_on` and
   `qc_materials.expiry_on`.

## A sample is rejected at the counter

1. `specima sample show <code>` shows the reasons and the custody trail.
2. Tell the client which reason applies; the client needs it to fix the next
   collection (a colder box, a full bottle, a shorter courier leg).
3. A rejected sample stays in the database with status `rejected`. Do not delete
   it: the rejection is part of the record, and the client may dispute it.

## A result looks wrong after release

1. Do not edit the released row. Enter an amendment: the released result moves
   to `amended`, a new value is verified and released, and both are in the audit
   trail.
2. `specima audit entity result <id>` lists every change to that result.

## The bench's day

```bash
specima report due --at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --within-hours 48 --out handover.csv
```

Lists the open tests whose hold window closes inside the horizon, soonest first,
with the hours left and whether the work was rushed. `report overdue` is the other
half: work whose window has already closed and needs a hold-time extension or a
rejection. A shift handover is the `--out` file plus the overdue list.

## A client asks what they owe

1. `specima report statement --client CODE --from DATE --to DATE` - invoiced,
   credited, paid, and `unapplied`: money received that nobody has applied to an
   invoice. The closing figure plus `unapplied` equals the sum of the invoice
   balances.
2. `specima invoice show <id>` for one document; `report receivables --at DATE`
   for the whole book.
3. If the client disputes a charge, `invoice credits <id>` lists what was credited
   back and why.

## A quote was accepted and the samples arrive

1. `specima quote order <quote> --sample <code>` orders the quoted tests at the
   prices the quote promised, not at today's list.
2. A price list that changes after the quote does not move the bill: the ordered
   test carries the quoted price.
3. `specima price set` records a new agreement; `specima price list --client CODE`
   shows what is in force.

## A date is refused as impossible

Three refusals guard the record against a timestamp that cannot be true, and each says
which date and which reference it was measured against:

| Command | Refused | Why |
| --- | --- | --- |
| `sample register --collected-at` | an instant after the database's clock | the hold window and every due date are measured from it |
| `sample receive --received-at` | an instant after the database's clock | a longer courier leg reads as an expired hold and rejects a good sample |
| `payment record --received-on` | a date after the database's clock | money cannot arrive tomorrow, and it would count in a period that has not started |

"Now" is the clock the database was opened with, not the wall clock, so a fixture, a
test or a replay uses one reference for every date it writes. When one of these refuses,
the date is what to check - the record and the clock - not the sample.

## Is the installation healthy?

```bash
specima doctor            # the checks, one per line
scripts/healthcheck.sh    # the same checks, exit 0/1/2, for a supervisor
```

`doctor` answers four questions: is the database directory writable, does the
database file exist, is the schema at the current version, and does the file
pass SQLite's integrity check. The container runs `scripts/healthcheck.sh` every
30 seconds, so `docker ps` already shows the answer; run it by hand when a
scheduled job reports that the command failed.

## Backup

```bash
sqlite3 /data/specima.db ".backup /backup/specima-$(date +%F).db"
```

Copy the backup off the machine. Restoring is copying the file back while no
Specima command is running.

## The database will not open

`specima db status` reports the path it tried and the reason. The three usual
causes are: the directory does not exist, the file is owned by another user, or
the file is on a network share that does not support SQLite's locking. Move it
to a local disk.
