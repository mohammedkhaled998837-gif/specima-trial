"""At month end the unbilled reports say exactly what the invoice run is about to charge."""

import json

import pytest

import lab_setup
from billing_setup import seed_release
from specima.store.db import Database
from test_money_days import PERIOD, Office
from test_rush_and_quotes import ORDER, QUOTE, RATE

AT = "--at 2026-03-31"
REPORTS = ("unbilled", "unbilled --detail", "unbilled-by-method", "unbilled-age")


@pytest.fixture
def desk(database: Database, monkeypatch: pytest.MonkeyPatch) -> Office:
    database.execute("UPDATE clients SET tax_rate_bp=500")
    office = Office(database, monkeypatch)
    office.day("2026-03-14T07:00:00")
    return office


def _sample(desk: Office, code: str) -> None:
    desk.run(
        f"sample register --client NW-1 --code {code} --matrix groundwater "
        "--collected-at 2026-03-14T07:00:00Z"
    )
    # Six months of hold time: the work is released long before its due date.
    desk.run(
        f"sample receive {code} --received-at 2026-03-14T07:00:00Z "
        "--temperature 4.5 --volume-ml 500 --hold-hours 4320"
    )


def _release(desk: Office, test: str) -> None:
    desk.db.execute("UPDATE sample_tests SET status='released' WHERE id=?", (test,))
    seed_release(desk.db, test)


def _values(desk: Office, at: str = AT) -> set[int]:
    return {
        sum(row.get("value_cents", row.get("price_cents", 0)) for row in rows)
        for rows in (desk.data(f"report {name} {at}") for name in REPORTS)
    }


def test_rushed_quoted_and_ordinary_work_add_up_to_the_bill(desk: Office) -> None:
    desk.run(f"{RATE} --amount 20")
    quote = desk.data(f"{QUOTE} --item IC-NO3/NO3")["number"]
    desk.run(f"quote send {quote}")
    desk.run(f"quote accept {quote}")
    desk.run(f"{RATE} --amount 25.01 --rush-bp 5000")
    for code, flag in (("RUSHED", " --rush"), ("PLAIN", "")):
        _sample(desk, code)
        _release(desk, desk.data(f"test order {code} {ORDER}{flag}")["id"])
    _sample(desk, "QUOTED")
    for test in desk.data(f"quote order {quote} --sample QUOTED")["tests"]:
        _release(desk, test)
    desk.day("2026-03-31")
    net = desk.data(f"invoice preview --client NW-1 {PERIOD}")["net_cents"]
    assert net == 3752 + 2501 + 2000
    assert _values(desk) == {net}
    assert _values(desk, "--at 2026-03-13") == {0}
    (row,) = desk.data(f"report unbilled {AT}")
    assert (row["oldest_release"], row["oldest_days"]) == ("2026-03-14", 17)
    assert desk.data(f"report unbilled-trend {AT}")[-1]["value_cents"] == net

    bill = desk.bill()
    assert _values(desk) == {0}
    # A later void brings the work back from that day, at the price it was billed at.
    desk.day("2026-04-05")
    desk.run(f"{RATE} --amount 99 --rush-bp 10000")
    desk.run(f"invoice void {bill} --reason error")
    assert _values(desk) == {0}
    assert _values(desk, "--at 2026-04-05") == {net}


def test_two_rates_name_the_quote_command(desk: Office) -> None:
    desk.run(f"{RATE} --amount 20")
    quote = desk.data(f"{QUOTE} --item IC-NO3/NO3")["number"]
    desk.run(f"quote send {quote}")
    desk.run(f"quote accept {quote}")
    desk.db.execute("UPDATE clients SET tax_rate_bp=1000")
    _sample(desk, "QUOTED")
    for test in desk.data(f"quote order {quote} --sample QUOTED")["tests"]:
        _release(desk, test)
    _sample(desk, "PLAIN")
    _release(desk, desk.data(f"test order PLAIN {ORDER}")["id"])
    desk.day("2026-03-31")
    refused = json.loads(desk.run(f"invoice build --client NW-1 {PERIOD}", refused=True))
    command = f"quote invoice {quote} --issue-date 2026-03-31"
    assert command in refused["error"]["message"]
    assert desk.data(command)["tax_rate_bp"] == 500
    assert desk.data(f"invoice build --client NW-1 {PERIOD}")["tax_rate_bp"] == 1000


def test_overlapping_lists_name_the_way_out(desk: Office) -> None:
    desk.run(f"{RATE} --amount 20")
    raised = desk.data(f"{RATE.replace('rates', 'spring').replace('01-01', '03-10')} --amount 22")
    step = 'price set --name "rates" --from 2026-01-01 --to 2026-03-09'
    assert '"rates" from 2026-01-01 and "spring" from 2026-03-10' in raised["warning"]
    assert step in raised["warning"]
    _sample(desk, "S-1")
    refused = desk.run(f"test order S-1 --method-analyte {lab_setup.METHOD_ANALYTE}", refused=True)
    assert step in json.loads(refused)["error"]["message"]
    assert "warning" not in desk.data(f"{RATE} --to 2026-03-09 --amount 20")
    assert desk.data(f"test order S-1 {ORDER}")["price_cents"] == 2200


def test_the_warning_names_two_lists_that_really_meet(desk: Office) -> None:
    lent = RATE.replace("rates", "lent").replace("2026-01-01", "2026-03-01")
    may = RATE.replace("rates", "may").replace("2026-01-01", "2026-05-01")
    assert "warning" not in desk.data(f"{lent} --to 2026-03-31 --amount 20")
    assert "warning" not in desk.data(f"{may} --amount 21")
    warning = desk.data(f"{RATE} --amount 22")["warning"]
    assert '"rates" from 2026-01-01 and "may" from 2026-05-01' in warning
    assert "lent" not in warning
