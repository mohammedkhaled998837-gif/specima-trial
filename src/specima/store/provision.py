"""The provision: what the overdue book is worth less than it says.

An aging table says how much is late; a provision says what the office expects not to collect,
bucket by bucket, at a rate that is a policy decision. Kept apart from the reports that count
the debt because the rate is a judgement and the count is a fact, and the two are read by
different people.
"""

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.money_reports import aging

DEFAULT_PROVISION_BP = {"current": 0, "1-30": 100, "31-60": 500, "61-90": 2_500, "90+": 5_000}


def provision(
    database: Database,
    *,
    at: str,
    rates: dict[str, int] | None = None,
    client_code: str | None = None,
) -> dict[str, Any]:
    """What the overdue book is worth less than it says, bucket by bucket.

    A receivables report says what clients owe. An accountant asks a different question: of
    that, how much will not arrive. The answer is a rate against each aging bucket - nothing
    on what is not late yet, more the longer it has been late - and the total is the provision
    the office carries against the debt.

    ``rates`` replaces the defaults for the buckets it names, in basis points, so a laboratory
    that has learned its own bad-debt pattern can say so without a code change. The buckets and
    the balances are the ones `aging` uses, so the two reports always add up to the same book.
    """
    chosen = dict(DEFAULT_PROVISION_BP)
    for bucket, basis_points in (rates or {}).items():
        if bucket not in chosen:
            raise InputError("unknown aging bucket", bucket=bucket, known=sorted(chosen))
        if basis_points < 0 or basis_points > 10_000:
            raise InputError(
                "a provision rate is between 0 and 100 percent",
                bucket=bucket,
                basis_points=basis_points,
            )
        chosen[bucket] = basis_points
    rows: list[dict[str, Any]] = []
    for bucket_row in aging(database, at=at, client_code=client_code):
        name = str(bucket_row["bucket"])
        owed = int(bucket_row["outstanding_cents"])
        basis_points = chosen[name]
        rows.append(
            {
                "bucket": name,
                "outstanding_cents": owed,
                "rate_bp": basis_points,
                "provision_cents": owed * basis_points // 10_000,
            }
        )
    return {
        "at": at,
        "buckets": rows,
        "outstanding_cents": sum(int(row["outstanding_cents"]) for row in rows),
        "provision_cents": sum(int(row["provision_cents"]) for row in rows),
    }


def provision_movement(
    database: Database,
    *,
    since: str,
    until: str,
    rates: dict[str, int] | None = None,
) -> dict[str, Any]:
    """What the provision was, what it is, and which bucket moved it.

    The figure an accountant asks for after the first one: a provision is a judgement that
    changes as the book ages, and a total that went up by 4,000 tells nobody whether the debt
    got worse or simply got older. Each bucket is measured at the two days and the difference is
    the movement, so the reason is in the row rather than in a conversation.

    The same rates are used at both days - the rate is the policy, the movement is the book - so
    a changed rate shows up as a decision rather than as drift.
    """
    start = parse_date(since[:10])
    end = parse_date(until[:10])
    if end < start:
        raise InputError("the window ends before it starts", since=since, until=until)
    opening = {row["bucket"]: row for row in provision(database, at=since, rates=rates)["buckets"]}
    closing = {row["bucket"]: row for row in provision(database, at=until, rates=rates)["buckets"]}
    rows: list[dict[str, Any]] = []
    for bucket in opening:
        before = int(opening[bucket]["provision_cents"])
        after = int(closing[bucket]["provision_cents"])
        rows.append(
            {
                "bucket": bucket,
                "opening_cents": before,
                "closing_cents": after,
                "movement_cents": after - before,
            }
        )
    return {
        "since": since,
        "until": until,
        "buckets": rows,
        "opening_cents": sum(int(row["opening_cents"]) for row in rows),
        "closing_cents": sum(int(row["closing_cents"]) for row in rows),
        "movement_cents": sum(int(row["movement_cents"]) for row in rows),
    }
