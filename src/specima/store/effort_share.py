"""Who uses the bench more than they pay for.

Two clients sending the same number of samples are not the same load: one orders a single field
parameter and the other a full suite, and the bench pays for that in instrument time and analyst
time. The volume reports count the work and the revenue reports count the money, and neither says
whether a client's share of the one matches their share of the other.

This sets each client's share of the tests ordered against their share of the billing, both in basis
points of the window's total. A client below zero carries more of the bench than they pay for, which
is the account to reprice; above zero is the account paying for capacity it does not use, which is
the one to keep quiet about.
"""

from typing import Any

from specima.store.base import Database
from specima.store.revenue_reports import revenue_by_client
from specima.store.sample_value import sample_value

BASIS_POINTS = 10_000


def effort_share(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the tests, their share of the bench, the billing and its share, and the gap.

    A client code narrows the rows, not the shares: the percentages stay shares of the whole
    laboratory, because a client's share of the bench is a fact about the laboratory and not about
    which rows were asked for.
    """
    tests: dict[str, int] = {}
    names: dict[str, str] = {}
    for row in sample_value(database, since=since, until=until, client_code=client_code):
        client = str(row["client"])
        names[client] = str(row["name"])
        tests[client] = tests.get(client, 0) + int(row["tests"])
    billed: dict[str, int] = {}
    for row in revenue_by_client(
        database, since=f"{since[:10]}T00:00:00Z", until=f"{until[:10]}T23:59:59Z"
    ):
        billed[str(row["client"])] = int(row["total_cents"])
    all_tests = sum(tests.values())
    all_billed = sum(billed.values())
    rows: list[dict[str, Any]] = []
    for client in sorted(set(tests) | set(billed)):
        client_tests = tests.get(client, 0)
        client_billed = billed.get(client, 0)
        tests_share = 0 if all_tests == 0 else client_tests * BASIS_POINTS // all_tests
        money_share = 0 if all_billed == 0 else client_billed * BASIS_POINTS // all_billed
        rows.append(
            {
                "client": client,
                "name": names.get(client, ""),
                "tests": client_tests,
                "tests_share_bp": tests_share,
                "billed_cents": client_billed,
                "revenue_share_bp": money_share,
                "gap_bp": money_share - tests_share,
            }
        )
    rows.sort(key=lambda item: (int(item["gap_bp"]), str(item["client"])))
    if client_code is not None:
        rows = [row for row in rows if row["client"] == client_code]
    return rows
