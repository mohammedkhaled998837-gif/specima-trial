"""Negotiated prices from the bench to a paid invoice."""

import json
from pathlib import Path

import pytest

import lab_setup
from billing_setup import seed_release
from specima.cli.main import main
from specima.clock import FixedClock
from specima.errors import InputError, SpecimaError
from specima.store import migrations
from specima.store.db import Database
from test_money_days import MARCH, PERIOD, Office

RATE = "price set --client NW-1 --name rates --from 2026-01-01 --method IC-NO3 --analyte NO3"
ORDER = f"--method-analyte {lab_setup.METHOD_ANALYTE}"
QUOTE = "quote create --client NW-1 --issue-date 2026-03-01 --valid-until 2026-03-31"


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
    desk.run(
        f"sample receive {code} --received-at 2026-03-14T07:00:00Z "
        "--temperature 4.5 --volume-ml 500 --hold-hours 48"
    )


def _release(desk: Office, test: str) -> None:
    desk.db.execute("UPDATE sample_tests SET status='released' WHERE id=?", (test,))
    seed_release(desk.db, test)


@pytest.mark.parametrize(
    ("price", "bp", "net", "tax", "payment"),
    [
        ("25.00", 5000, 3750, 188, "39.38"),
        ("25.01", 5000, 3752, 188, "39.40"),
        ("25.00", 10000, 5000, 250, "52.50"),
    ],
)
def test_paid_rush_order(
    desk: Office, *, price: str, bp: int, net: int, tax: int, payment: str
) -> None:
    desk.run(f"{RATE} --amount {price} --rush-bp {bp}")
    _sample(desk, "S-101")
    ordered = desk.data(f"test order S-101 {ORDER} --rush")
    assert "warning" not in ordered
    test = ordered["id"]
    run = desk.data(f"run create --method {lab_setup.METHOD} --analyst bench")["id"]
    desk.run(f"run attach {run} --test-id {test} --position 1")
    desk.run(f"run start {run}")
    desk.run(f"run control {run} --material {lab_setup.QC_MATERIAL} {ORDER} --value 10")
    result = desk.data(f"result enter {test} --value 7.4")["id"]
    desk.run(f"run complete {run}")
    desk.run(f"--actor reviewer result verify {result}")
    desk.run(f"--actor reviewer result release {result}")
    desk.day("2026-03-31")
    preview = desk.data(f"invoice preview --client NW-1 {PERIOD}")
    assert preview["lines"][0]["description"] == "S-101, Nitrate by IC-NO3 (rush)"
    number = desk.bill()
    desk.pay(number, "TRANSFER", payment)
    bill = desk.data(f"invoice show {number}")
    assert (bill["net_cents"], bill["tax_cents"], bill["paid_cents"]) == (net, tax, net + tax)
    assert (bill["status"], bill["outstanding_cents"]) == ("paid", 0)
    (line,) = desk.data(f"invoice lines {number}")
    assert line["description"] == "S-101, Nitrate by IC-NO3 (rush)"
    assert (line["kind"], line["amount_cents"]) == ("test", net)


def test_rush_warning_and_validation(desk: Office) -> None:
    for bp in ("-1", "10001", "2.5"):
        error = json.loads(desk.run(f"{RATE} --amount 25 --rush-bp {bp}", refused=True))
        assert error["error"]["code"] == "SP-1000"
        assert "basis points (5000 is 50%)" in error["error"]["message"]
    _sample(desk, "FREE")
    warning = desk.data(f"test order FREE {ORDER} --rush")["warning"]
    assert "No rush surcharge is in force for this client and test" in warning
    assert "price set --rush-bp" in warning
    _sample(desk, "ZERO")
    desk.run(f"{RATE} --amount 25 --rush-bp 0")
    result = desk.runner.invoke(
        main, ["--db", str(desk.db.path), *f"test order ZERO {ORDER} --rush".split()]
    )
    assert result.exit_code == 0
    assert warning in result.output


def _reports(desk: Office, premium: int, billed: int, window: str = MARCH) -> None:
    (account,) = desk.data(f"report rush-revenue {window} --client NW-1")
    (month,) = desk.data(f"report rush-pace {window}")
    (method,) = desk.data(f"report rush-method {window}")
    assert account["rush_cents"] == month["rush_cents"] == method["premium_cents"] == premium
    assert account["billed_cents"] == month["billed_cents"] == billed
    assert account["base_cents"] == billed - premium


def test_line_credits_and_corrections_follow_their_dates(desk: Office) -> None:
    desk.run(f"{RATE} --amount 25 --rush-bp 5000")
    for code in ("FIRST", "SECOND", "NORMAL"):
        _sample(desk, code)
        flag = "" if code == "NORMAL" else "--rush"
        _release(desk, desk.data(f"test order {code} {ORDER} {flag}")["id"])
    desk.day("2026-03-31")
    number = desk.bill()
    lines = desk.data(f"invoice lines {number}")
    positions = {line["description"].split(",")[0]: line["position"] for line in lines}
    _reports(desk, 2500, 10000)
    desk.run(
        f"invoice credit {number} --line {positions['FIRST']} --amount 37.50 "
        "--issued-on 2026-03-31 --reason error"
    )
    _reports(desk, 1250, 6250)
    desk.day("2026-04-01")
    command = f"invoice correct {number} --line {positions['SECOND']} --reason count"
    desk.run(command + " --quantity 2")
    april = "--from 2026-04-01 --to 2026-04-30"
    _reports(desk, 1250, 3750, april)
    desk.run(command + " --quantity 0")
    _reports(desk, -1250, -3750, april)
    _reports(desk, 1250, 6250)


def test_reissue_keeps_old_wording_and_void_reverses_the_premium(desk: Office) -> None:
    desk.run(f"{RATE} --amount 25 --rush-bp 5000")
    _sample(desk, "S-101")
    _release(desk, desk.data(f"test order S-101 {ORDER} --rush")["id"])
    desk.day("2026-03-31")
    bill = desk.bill(issued=False)
    old = "Released test tst_archived"
    desk.db.execute("UPDATE invoice_lines SET description=?", (old,))
    desk.run(f"invoice issue {bill}")
    desk.run(f"invoice void {bill} --reason error")
    _reports(desk, 0, 0)
    new = desk.data(f"invoice reissue {bill} --on 2026-03-31")["number"]
    for number in (bill, new):
        assert desk.data(f"invoice lines {number}")[0]["description"] == old
    _reports(desk, 1250, 3750)


@pytest.mark.parametrize("advance", [True, False])
def test_unequal_quantities_keep_the_quote_terms(desk: Office, *, advance: bool) -> None:
    desk.run("catalog analyte-add --code PB --name Lead --unit mg/L")
    desk.run(
        "catalog method-analyte-add --method IC-NO3 --analyte PB --unit mg/L "
        "--detection-limit 0.1 --reporting-limit 0.5 --hold-hours 48 --price-cents 1000"
    )
    desk.run(f"{RATE} --amount 25.01 --rush-bp 10000")
    quote = desk.data(f"{QUOTE} --item IC-NO3/NO3:2 --item IC-NO3/PB")["number"]
    desk.run(f"quote send {quote}")
    desk.run(f"quote accept {quote}")
    desk.run(f"{RATE} --amount 30")
    desk.db.execute("UPDATE clients SET tax_rate_bp=1000")
    if advance:
        bill = desk.data(f"quote invoice {quote} --issue-date 2026-03-14")["number"]
        desk.run(f"invoice issue {bill}")
    for code, count in (("S-1", 2), ("S-2", 1)):
        _sample(desk, code)
        command = f"quote order {quote} --sample {code}"
        tests = desk.data(command)["tests"]
        assert len(tests) == count
        for test in tests:
            _release(desk, test)
        if count == 2:
            assert "already ordered" in desk.run(command, refused=True)
        lines = desk.data(f"quote show {quote}")["lines"]
        assert [line["remaining"] for line in lines] == [count - 1, 0]
    _sample(desk, "S-3")
    assert "3 agreed, 3 ordered" in desk.run(f"quote order {quote} --sample S-3", refused=True)
    desk.day("2026-03-31")
    if not advance:
        bill = desk.bill()
    shown = desk.data(f"invoice show {bill}")
    assert (shown["net_cents"], shown["tax_cents"], shown["total_cents"]) == (6002, 300, 6302)
    assert [i["number"] for i in desk.data(f"quote explain {quote}")["invoices"]] == [bill]
    desk.pay(bill, "PAID", "63.02")
    assert "nothing released" in desk.run(f"invoice build --client NW-1 {PERIOD}", refused=True)
    desk.run(f"quote invoice {quote} --issue-date 2026-03-31", refused=True)
    if advance:
        correction = desk.data(f"invoice correct {bill} --line 1 --quantity 1 --reason count")
        assert correction["change_cents"] == -2626
        assert desk.data("payment receipt PAID")["unapplied_cents"] == 2626
        assert desk.data(f"quote show {quote}")["lines"][0]["remaining"] == 0
    desk.run("db check-books")


def test_error_family_and_document_lookup(desk: Office) -> None:
    assert isinstance(InputError("invalid"), SpecimaError)
    for command, kind in [
        ("invoice show INV-2026-99999", "invoice"),
        ("invoice lines INV-2026-99999", "invoice"),
        ("payment receipt MISSING", "payment"),
        ("quote show QT-2026-99999", "quote"),
    ]:
        error = json.loads(desk.run(command, refused=True))["error"]
        assert error["code"] == "SP-1001"
        assert f"no such {kind}" in error["message"]
    command = (
        "payment record --client NW-1 --amount 1 --reference R1 "
        "--method cash --received-on 2026-03-14"
    )
    payment = desk.data(command)
    error = json.loads(desk.run(command, refused=True))["error"]
    assert error["code"] == "SP-1002"
    assert "R1" in error["message"]
    assert payment["id"] in error["message"]


def test_upgrade_keeps_a_cancelled_order_spent_and_copies_the_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Database(tmp_path / "old.db", FixedClock(lab_setup.START)) as db:
        versions = migrations.load_migrations()
        with monkeypatch.context() as patch:
            patch.setattr(migrations, "load_migrations", lambda: versions[:23])
            migrations.apply_migrations(db)
            lab_setup._seed_catalog(db)
            desk = Office(db, monkeypatch)
            desk.day("2026-03-14T07:00:00")
            desk.run(f"{RATE} --amount 25 --rush-bp 500")
            quote = desk.data(f"{QUOTE} --item IC-NO3/NO3")["number"]
            desk.run(f"quote send {quote}")
            desk.run(f"quote accept {quote}")
            _sample(desk, "OLD")
            (test,) = desk.data(f"quote order {quote} --sample OLD")["tests"]
            desk.run(f"test cancel {test} --reason withdrawn")
        for command in (f"{RATE} --amount 25 --rush-bp 5000", "price list --client NW-1"):
            assert "then run specima db init" in desk.run(command, refused=True)
        desk.run("db init")
        assert db.query_all("PRAGMA foreign_key_check") == []
        assert desk.data("price list --client NW-1")[0]["rush_surcharge_bp"] == 500
        _sample(desk, "NEW")
        assert "1 agreed, 1 ordered" in desk.run(f"quote order {quote} --sample NEW", refused=True)
        desk.run(f"{RATE} --amount 25 --rush-bp 10000")
        desk.run("client add --code NW-2 --name South")
        copied = desk.data(
            "price copy --from-client NW-1 --to-client NW-2 --name rates --from 2026-03-01"
        )
        assert copied[0]["rush_surcharge_bp"] == 10000


def test_partial_line_credits_round_together(desk: Office) -> None:
    desk.run(f"{RATE} --amount 25 --rush-bp 5000")
    _sample(desk, "PART")
    _release(desk, desk.data(f"test order PART {ORDER} --rush")["id"])
    desk.day("2026-03-31")
    number = desk.bill()
    credit = f"invoice credit {number} --line 1 --reason adjustment --issued-on 2026-03-31"
    desk.run(f"{credit} --amount 0.01")
    _reports(desk, 1250, 3749)
    desk.run(f"{credit} --amount 0.01")
    _reports(desk, 1249, 3748)
    desk.run(f"{credit} --amount 37.48")
    _reports(desk, 0, 0)


def test_quotes_and_rush_amounts_stay_on_the_right_account(desk: Office) -> None:
    desk.run(f"{RATE} --amount 25 --rush-bp 5000")
    for code, tax, bp in (("NW-2", 0, 10000), ("NW-3", 1000, 5000)):
        desk.run(f"client add --code {code} --name {code} --tax-bp {tax}")
        desk.run(RATE.replace("NW-1", code) + f" --amount 25 --rush-bp {bp}")
    quote = desk.data(f"{QUOTE} --item IC-NO3/NO3")["number"]
    for code in ("NW-2", "NW-3"):
        desk.run(
            f"sample register --client {code} --code {code} --matrix groundwater "
            "--collected-at 2026-03-14T07:00:00Z"
        )
        _release(desk, desk.data(f"test order {code} {ORDER} --rush")["id"])
    desk.day("2026-03-31")
    for code, total in (("NW-2", 5000), ("NW-3", 4125)):
        bill = desk.data(f"invoice build --client {code} {PERIOD}")
        assert bill["total_cents"] == total
        desk.run(f"invoice issue {bill['number']}")
    assert desk.data(f"quote explain {quote}")["invoices"] == []
    accounts = desk.data(f"report rush-revenue {MARCH}")
    assert [(r["client"], r["rush_cents"]) for r in accounts] == [("NW-2", 2500), ("NW-3", 1250)]
    assert desk.data(f"report rush-pace {MARCH} --client NW-2")[0]["rush_cents"] == 2500
    assert desk.data(f"report rush-method {MARCH}")[0]["premium_cents"] == 3750
