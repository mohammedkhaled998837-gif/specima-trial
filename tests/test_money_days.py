"""Office commands on either side of a month end."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import click
import pytest
from click.testing import CliRunner

import desk_day
import lab_setup
from billing_setup import _seed, seed_release
from specima.cli.main import main
from specima.clock import FixedClock
from specima.store import migrations
from specima.store.audit import AuditLog
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.testing import TestRepository as Orders

MARCH = "--from 2026-03-01 --to 2026-03-31"
APRIL = "--from 2026-04-01 --to 2026-04-30"
PERIOD = "--period 2026-03-01..2026-03-31 --issue-date 2026-03-31"
FIRST = "INV-2026-00001"


class Office:
    def __init__(self, db: Database, patch: pytest.MonkeyPatch) -> None:
        self.db = db
        self.patch = patch
        self.runner = CliRunner()
        self.day("2026-03-31")

    def day(self, day: str) -> None:
        instant = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
        self.patch.setattr(desk_day, "OPENING", instant)
        self.db.clock = FixedClock(instant)

    def run(self, command: str, *, refused: bool = False, path: Path | None = None) -> str:
        result = self.runner.invoke(
            main, ["--db", str(path or self.db.path), "--json", *command.split()]
        )
        if refused:
            assert result.exit_code in (1, 2), (command, result.exception)
            assert result.stdout
        else:
            assert result.exit_code == 0, (command, result.output, result.exception)
        return result.stdout

    def data(self, command: str) -> Any:
        return json.loads(self.run(command))

    def bill(self, *, units: int = 0, amount: str = "100", issued: bool = True) -> str:
        number = str(self.data(f"invoice build --client NW-1 {PERIOD}")["number"])
        if units:
            self.run(
                f"invoice add-line {number} --description storage --amount {amount} "
                f"--quantity {units}"
            )
            self.run(f"invoice remove-line {number} --position 1")
        if issued:
            self.run(f"invoice issue {number}")
        return number

    def receive(self, ref: str, amount: str, day: str = "2026-03-31", client: str = "NW-1") -> None:
        self.run(
            f"payment record --client {client} --reference {ref} --amount {amount} "
            f"--method cash --received-on {day}"
        )

    def pay(self, number: str, ref: str, amount: str) -> None:
        self.receive(ref, amount)
        self.run(f"payment allocate {ref} --invoice {number} --amount {amount}")


@pytest.fixture
def office(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Office]:
    with Database(tmp_path / "office.db", FixedClock(desk_day.OPENING)) as db:
        apply_migrations(db)
        _seed(db)
        yield Office(db, monkeypatch)


def test_unapply_leaves_the_other_receipt_and_all_details(office: Office) -> None:
    bill = office.bill(issued=False)
    office.run(f"invoice add-line {bill} --description storage --amount 40")
    office.run(f"invoice issue {bill}")
    office.pay(bill, "A", "26.25")
    office.pay(bill, "B", "42.00")
    refused = office.run(f"invoice void {bill} --reason error", refused=True)
    assert all(
        word in refused for word in ("payment unapply", "--invoice", "--reason", "invoice void")
    )
    blocked = office.run("payment reverse B --reason correction", refused=True)
    assert f'payment unapply "B" --invoice {bill}' in json.loads(blocked)["error"]["message"]
    office.run(f"payment unapply B --invoice {bill} --reason error")
    shown = office.data(f"invoice show {bill}")
    assert (shown["paid_cents"], shown["outstanding_cents"], shown["status"]) == (
        2625,
        4200,
        "part_paid",
    )
    assert [r["reference"] for r in office.data(f"invoice payments {bill}")] == ["A"]
    assert office.data("payment receipt B")["unapplied_cents"] == 4200
    assert office.data("report receivables --at 2026-03-31")[0]["outstanding_cents"] == 4200
    assert office.data(f"invoice explain {shown['id']}")["settled_cents"] == 2625
    office.run("db check-books")


@pytest.mark.parametrize("status", ["on_hold", "closed"])
def test_bulk_bills_work_despite_a_later_stop(office: Office, status: str) -> None:
    office.run(f"client status NW-1 --set {status}")
    for option in ("--dry-run", ""):
        row = office.data(f"invoice bill-all {PERIOD} {option}")[0]
        assert status.replace("_", " ") in row["note"]
        assert (row["lines"], row["net_cents"], row["tax_cents"]) == (1, 2500, 125)
        assert row["total_cents"] == 2625
    assert office.data(f"invoice bill-all {PERIOD}")[0]["status"] == "skipped"


def test_full_line_reverses_its_tax_in_the_credit_month(office: Office) -> None:
    bill = office.bill(units=1, amount="40")
    office.day("2026-04-01")
    office.run("client update NW-1 --tax-bp 2000")
    office.run(f"invoice credit {bill} --line 2 --amount 40 --issued-on 2026-04-01 --reason error")
    note = office.data(f"invoice credits {bill}")[0]
    assert (note["net_cents"], note["tax_cents"], note["amount_cents"]) == (4000, 200, 4200)
    assert office.data(f"report vat {MARCH}")["totals"]["tax_after_credits_cents"] == 200
    assert office.data(f"report vat {APRIL}")["totals"]["tax_after_credits_cents"] == -200
    vat = office.data("report vat --from 2026-03-01 --to 2026-04-30")["totals"]
    assert (vat["net_after_credits_cents"], vat["tax_after_credits_cents"]) == (0, 0)


@pytest.mark.parametrize("paid", [False, True])
def test_quantity_corrections_use_the_last_quantity_and_original_terms(
    office: Office, paid: bool
) -> None:
    office.run("client update NW-1 --tax-bp 0")
    bill = office.bill(units=10)
    if paid:
        office.pay(bill, "P", "1000")
    march = office.run(f"report ledger --client NW-1 {MARCH}")
    office.day("2026-04-10")
    office.run("client update NW-1 --tax-bp 2000")
    office.run(
        "price set --client NW-1 --name rates --from 2026-04-01 "
        "--method IC-NO3 --analyte NO3 --amount 130"
    )
    for quantity, change in [(9, -10000), (11, 20000), (11, 0), (8, -30000)]:
        result = office.data(
            f"invoice correct {bill} --line 2 --quantity {quantity} --reason count"
        )
        assert result["change_cents"] == change
        assert office.run(f"report ledger --client NW-1 {MARCH}") == march
    original = office.data(f"invoice show {bill}")
    assert original["total_cents"] == 100000
    assert original["due_date"] == "2026-04-30"
    assert original["corrections"][-1]["quantity"] == 8
    if paid:
        assert original["status"] == "paid"
        assert office.data("payment receipt P")["unapplied_cents"] == 20000
    assert office.data(f"report statement --client NW-1 {APRIL}")["closing_cents"] == (
        -20000 if paid else 80000
    )
    office.run("db check-books")


def test_returned_credit_cannot_be_refunded_or_applied_again(office: Office) -> None:
    bill = office.bill()
    office.receive("R", "15")
    refund = "payment refund R --amount 15 --method cash --refunded-on 2026-03-31 --reason excess"
    office.run(refund)
    for command in (
        refund,
        "payment apply-oldest R",
        "payment reverse R --reason excess",
        f"payment allocate R --invoice {bill} --amount 1",
    ):
        office.run(command, refused=True)
    assert office.data("payment receipt R")["unapplied_cents"] == 0


def test_future_money_and_duplicate_references_are_refused(office: Office) -> None:
    office.receive("R", "15")
    bill = office.bill(issued=False)
    for command in (
        "payment record --client NW-1 --reference FUT --amount 1 "
        "--method cash --received-on 2026-04-01",
        "payment refund R --amount 1 --method cash --refunded-on 2026-04-01 --reason x",
        f"invoice issue {bill} --on 2026-04-01",
    ):
        assert "future" in office.run(command, refused=True)
    office.run(f"invoice issue {bill}")
    for action in ("credit --amount 1", "write-off", "discount --percent 1"):
        name, _, options = action.partition(" ")
        command = f"invoice {name} {bill} {options} --issued-on 2026-04-01 --reason x"
        assert "future" in office.run(command, refused=True)
    office.run(f"invoice plan {bill} --agreed-on 2026-04-01 --first-on 2026-04-10 --count 2")
    office.day("2026-12-11")
    for day in ("2026-04-24", "2026-10-29"):
        office.receive(day, "15", day)
        office.run(
            f"payment record --client NW-1 --reference {day} --amount 15 "
            f"--method cash --received-on {day}",
            refused=True,
        )
        assert office.data(f"report deposit-slip --on {day} --method cash")["total_cents"] == 1500


def test_a_correction_that_fails_leaves_nothing_behind(
    office: Office, monkeypatch: pytest.MonkeyPatch
) -> None:
    bill = office.bill(units=10)
    office.pay(bill, "P", "1050")
    office.day("2026-04-10")
    before = office.run(f"report ledger --client NW-1 {APRIL}")
    record = AuditLog.record

    def fail(self: AuditLog, **entry: Any) -> Any:
        if entry["action"] == "invoice.correct":
            raise OSError("disk full")
        return record(self, **entry)

    with monkeypatch.context() as patch:
        patch.setattr(AuditLog, "record", fail)
        result = office.runner.invoke(
            main,
            [
                "--db",
                str(office.db.path),
                *f"invoice correct {bill} --line 2 --quantity 9 --reason count".split(),
            ],
        )
        assert result.exit_code != 0
    assert office.run(f"report ledger --client NW-1 {APRIL}") == before
    assert office.data(f"invoice credits {bill}") == []
    shown = office.data(f"invoice show {bill}")
    assert (shown["paid_cents"], shown["status"]) == (105000, "paid")


WINDOW_REPORTS = [
    "analyte-mix",
    "matrix-mix",
    "rush-method",
    "price-index",
    "client-price",
    "quote-concession",
    "quote-funnel",
    "quote-conversion",
    "quote-response",
    "instrument-payback",
    "instrument-cost",
    "instrument-cost-pace",
    "sample-value",
    "rejection-value",
    "hold-value",
    "credit-method",
    "price-drift",
    "client-price-drift",
    "site-revenue",
    "provision-movement",
    "billing-lag",
    "void-invoices",
    "void-reasons",
    "client-growth",
    "receipt-weekday",
    "part-payments",
    "quote-invoice-lag",
    "quote-price-gap",
    "revenue-month",
    "rush-revenue",
    "revenue-quarter",
    "tax-by-client",
    "tax-month",
    "tax-quarter",
    "vat",
    "zero-rated",
    "chase-effect",
    "late-fees",
    "invoice-fate",
    "invoice-size",
    "reminders",
    "instrument-revenue",
    "cashflow",
    "credit-reasons",
    "credit-note-age",
    "credit-pace",
    "credit-share",
    "credits",
    "receipts",
    "collection-rate",
    "payment-mix",
    "receipts-month",
    "card-share-pace",
    "receipts-pace",
    "dso",
    "dso-over-terms",
    "dso-pace",
    "dso-month",
    "cashbook",
    "refund-share",
    "refunds",
    "writeoff-pace",
    "writeoff-reasons",
    "writeoff-share",
    "writeoffs",
    "audit-money",
    "application-lag",
    "movements",
]

DAY_REPORTS = [
    "quote-lapsed",
    "quote-expiry",
    "aging",
    "client-balance",
    "client-credit",
    "credit-age",
    "credit-headroom",
    "plan-book",
    "plan-schedule",
    "plan-shortfall",
    "provision",
    "client-lifetime",
    "price-gap",
    "receivables",
    "receivable-trend",
    "chase",
    "late-fee-candidates",
    "credit-cover",
    "credit-usage",
    "exposure",
    "forecast",
    "writeoff-candidates",
    "unapplied-age",
    "unapplied-by-client",
    "unbilled",
    "unbilled-age",
    "unbilled-by-method",
    "unbilled-trend",
]


def _march_commands() -> list[str]:
    reports = [f"{name} {MARCH}" for name in WINDOW_REPORTS]
    reports.extend(f"{name} --at 2026-03-31" for name in DAY_REPORTS)
    reports.extend(
        f"{name} --from 2026-03-01T00:00:00Z --to 2026-04-01T00:00:00Z"
        for name in (
            "bench-value",
            "revenue",
            "revenue-kind",
            "revenue-method",
            "client-concentration",
        )
    )
    reports.extend(
        (
            f"statement --client NW-1 {MARCH}",
            f"ledger --client NW-1 {MARCH}",
            f"settlement-days {MARCH} --at 2026-03-31",
            "deposit-slip --on 2026-03-31 --method cash",
        )
    )
    return reports


def _march(office: Office) -> dict[str, str]:
    return {r: office.run("report " + r) for r in _march_commands()}


def _quote(office: Office, units: int, day: str) -> str:
    quote = office.data(
        f"quote create --client NW-1 --issue-date {day} "
        f"--valid-until 2027-01-01 --item IC-NO3/NO3:{units}"
    )["id"]
    office.run(f"quote send {quote}")
    office.run(f"quote accept {quote}")
    bill = office.data(f"quote invoice {quote} --issue-date {day}")["number"]
    office.run(f"invoice issue {bill}")
    return str(bill)


def _price(office: Office, amount: str) -> None:
    office.run(
        "price set --client NW-1 --name rates --from 2026-01-01 "
        f"--method IC-NO3 --analyte NO3 --amount {amount}"
    )


def test_march_reprints_after_april_and_backup(office: Office, tmp_path: Path) -> None:
    office.run("client update NW-1 --tax-bp 0")
    _price(office, "100")
    first = _quote(office, 10, "2026-03-20")
    second = _quote(office, 5, "2026-03-21")
    office.pay(first, "R", "300")
    office.receive("X", "15")
    march = _march(office)
    statement = office.data(f"report statement --client NW-1 {MARCH}")
    assert (statement["invoiced_cents"], statement["closing_cents"]) == (150000, 118500)
    office.day("2026-04-01")
    office.run(f"invoice correct {first} --line 1 --quantity 8 --reason count")
    office.day("2026-04-02")
    office.run(f"invoice void {second} --reason cancelled")
    office.day("2026-04-03")
    office.run(f"payment unapply R --invoice {first} --reason error")
    office.day("2026-04-04")
    office.run(
        "payment refund R --amount 300 --method cash --refunded-on 2026-04-04 --reason error"
    )
    office.day("2026-04-05")
    office.run("payment reverse X --reason error")
    office.day("2026-04-06")
    office.run(f"invoice write-off {first} --reason closed --issued-on 2026-04-06")
    _price(office, "130")
    office.run("client update NW-1 --tax-bp 2000")
    after = _march(office)
    assert [name for name in march if march[name] != after[name]] == []
    ledger = office.data(f"report ledger --client NW-1 {APRIL}")
    assert [(r["day"], r["amount_cents"]) for r in ledger] == [
        ("", 0),
        ("2026-04-01", -20000),
        ("2026-04-02", -50000),
        ("2026-04-04", 30000),
        ("2026-04-05", 1500),
        ("2026-04-06", -80000),
    ]
    assert ledger[0]["balance_cents"] == 118500
    assert ledger[-1]["balance_cents"] == 0
    journal = office.data(f"report movements {APRIL} --client NW-1")
    assert [r["kind"] for r in journal] == [
        "credit",
        "void",
        "unapply",
        "refund",
        "reverse",
        "write_off",
    ]
    assert [
        (r["day"], r["charge_cents"], r["applied_cents"], r["cash_cents"]) for r in journal
    ] == [
        ("2026-04-01", -20000, 0, 0),
        ("2026-04-02", -50000, 0, 0),
        ("2026-04-03", 0, -30000, 0),
        ("2026-04-04", 0, 0, -30000),
        ("2026-04-05", 0, 0, -1500),
        ("2026-04-06", -80000, 0, 0),
    ]
    april = office.data(f"report revenue-month {APRIL}")[0]
    assert (april["total_cents"], april["credited_cents"], april["paid_cents"]) == (
        -50000,
        100000,
        -30000,
    )
    backup = tmp_path / "copy.db"
    fresh = tmp_path / "fresh.db"
    office.run(f"db backup --to {backup}")
    office.run("db init", path=fresh)
    office.run(f"db restore --from {backup}", path=fresh)
    for period in (MARCH, APRIL):
        command = f"report ledger --client NW-1 {period}"
        assert office.run(command, path=fresh) == office.run(command)


def _no_debt(office: Office, bill: str, status: str) -> None:
    assert office.data("invoice list") == []
    assert office.data(f"invoice list --status {status}")[0]["outstanding_cents"] == 0
    for name in ("show", "explain"):
        doc = office.data(f"invoice {name} {bill}")
        assert (doc["total_cents"], doc["outstanding_cents"]) == (2625, 0)
    exported = next(csv.DictReader(office.run("invoice export").splitlines()))
    assert (exported["status"], exported["outstanding_cents"]) == (status, "0")


def test_draft_or_cancelled_draft_leaves_the_books_alone(office: Office) -> None:
    before = _march(office)
    bill = office.bill(issued=False)
    assert before == _march(office)
    _no_debt(office, bill, "draft")
    office.run(f"invoice void {bill} --reason duplicate")
    _no_debt(office, bill, "void")
    after = _march(office)
    assert [name for name in before if before[name] != after[name]] == []


def test_client_filters_and_month_boundary(office: Office) -> None:
    office.run("client add --code NW-2 --name South")
    office.receive("R", "15")
    office.receive("S", "99", client="NW-2")
    office.day("2026-04-01")
    office.receive("A", "30", "2026-04-01")
    for period, expected in ((MARCH, 1500), (APRIL, 3000)):
        assert office.data(f"report statement --client NW-1 {period}")["paid_cents"] == expected
        assert (
            office.data(f"report payment-mix --client NW-1 {period}")[0]["received_cents"]
            == expected
        )
    for name in ("client-credit", "unapplied-age", "unapplied-by-client", "client-balance"):
        rows = office.data(f"report {name} --at 2026-03-31 --client NW-1")
        assert [r["client"] for r in rows] == ["NW-1"]
    ages = office.data("report credit-age --at 2026-03-31 --client NW-1")
    assert sum(row["unapplied_cents"] for row in ages) == 1500
    assert len(office.data(f"report audit-money {MARCH} --client NW-1")) == 1


def test_supplement_tax_full_credit_and_interest(office: Office) -> None:
    office.run("client update NW-1 --tax-bp 1000")
    bill = office.bill(units=10)
    office.day("2026-05-10")
    office.run("client update NW-1 --tax-bp 2000")
    before = office.data(f"invoice show {bill}")
    change = office.data(f"invoice correct {bill} --line 2 --description courier --reason wording")
    assert change["change_cents"] == 0
    assert office.data(f"invoice show {bill}")["due_date"] == before["due_date"]
    fee = office.data(f"invoice late-fee {bill} --as-of 2026-05-10 --rate-bp 1000")
    assert (fee["net_cents"], fee["tax_cents"]) == (301, 0)
    charge = f"invoice add-line {bill} --description courier --amount 100"
    assert "--taxable" in office.run(charge, refused=True)
    extra = office.data(charge + " --taxable")
    assert (extra["total_cents"], extra["tax_cents"]) == (11000, 1000)
    vat = office.data("report vat --from 2026-05-10 --to 2026-05-10")["totals"]
    assert vat["tax_cents"] == 1000
    for number, amount in ((bill, 1100), (extra["number"], 110)):
        office.run(f"invoice credit {number} --amount {amount} --issued-on 2026-05-10 --reason all")
    vat = office.data("report vat --from 2026-03-01 --to 2026-05-10")["totals"]
    assert (vat["net_after_credits_cents"], vat["tax_after_credits_cents"]) == (0, 0)


def test_year_end_and_late_entry_keep_the_document_dates(office: Office) -> None:
    office.day("2025-12-20")
    office.run("client update NW-1 --tax-bp 0")
    office.run(
        "price set --client NW-1 --name base --from 2025-01-01 "
        "--method IC-NO3 --analyte NO3 --amount 160"
    )
    source = _quote(office, 1, "2025-12-20")
    year = "--from 2025-01-01 --to 2025-12-31"
    previous = office.run(f"report revenue-quarter {year}")
    office.day("2026-01-15")
    office.run(f"invoice void {source} --reason wrong")
    new = office.data(f"invoice reissue {source} --on 2026-01-15")["number"]
    jan = "--from 2026-01-01 --to 2026-01-31"
    snapshot = office.run(f"report statement --client NW-1 {jan}")
    office.day("2026-02-03")
    office.run(f"invoice credit {new} --amount 41 --reason error --issued-on 2026-02-03")
    assert office.run(f"report revenue-quarter {year}") == previous
    assert json.loads(previous)[0]["total_cents"] == 16000
    assert office.run(f"report statement --client NW-1 {jan}") == snapshot
    entries = office.data(f"report ledger --client NW-1 {jan}")
    assert sorted(r["amount_cents"] for r in entries) == [-16000, 0, 16000]
    feb = office.data("report statement --client NW-1 --from 2026-02-01 --to 2026-02-28")
    assert (feb["opening_cents"], feb["credited_cents"], feb["closing_cents"]) == (
        16000,
        4100,
        11900,
    )
    office.receive("LATE", "10", "2026-01-23")
    assert office.data(f"report statement --client NW-1 {jan}")["paid_cents"] == 1000


@pytest.mark.parametrize(
    ("date", "label"), [("20", "wording"), ("20", "storage"), ("19", "courier")]
)
def test_retyping_does_not_backdate_a_replacement(office: Office, date: str, label: str) -> None:
    office.day("2026-11-20")
    source = office.data(
        "invoice build --client NW-1 --period 2026-03-01..2026-03-31 --issue-date 2026-11-20"
    )["number"]
    office.run(f"invoice issue {source}")
    nov = "report statement --client NW-1 --from 2026-11-01 --to 2026-11-30"
    before = office.run(nov)
    office.day("2026-12-11")
    office.run(f"invoice void {source} --reason error")
    office.run("client update NW-1 --tax-bp 2000")
    refusal = office.run(f"invoice reissue {source} --on 2026-11-{date}", refused=True)
    assert "2026-12-11" in refusal
    replacement = office.data(
        f"invoice build --client NW-1 --period 2026-03-01..2026-03-31 --issue-date 2026-11-{date}"
    )["number"]
    office.run(f"invoice add-line {replacement} --description {label} --amount 40")
    office.run(f"invoice remove-line {replacement} --position 1")
    assert "invoice issue" in office.run(f"invoice issue {replacement}", refused=True)
    office.run(f"invoice issue {replacement} --on 2026-12-11")
    assert office.run(nov) == before
    assert office.data(f"invoice bill-all {PERIOD}")[0]["status"] == "skipped"
    assert "already billed" in office.run(f"invoice reissue {source} --on 2026-12-11", refused=True)
    dec = office.data("report statement --client NW-1 --from 2026-12-11 --to 2026-12-11")
    assert (dec["opening_cents"], dec["invoiced_cents"], dec["closing_cents"]) == (2625, 1575, 4200)
    _quote(office, 1, "2026-11-20")
    assert office.data(nov)["invoiced_cents"] == 5625


def test_overdue_work_and_check_reports(office: Office) -> None:
    office.run("client update NW-1 --tax-bp 0")
    _price(office, "100")
    first = _quote(office, 1, "2026-03-15")
    office.pay(first, "FULL", "100")
    _price(office, "130")
    second = _quote(office, 1, "2026-03-25")
    office.run(f"invoice discount {second} --percent 10 --reason terms --issued-on 2026-03-31")
    office.pay(second, "PART", "17")
    entries = office.data(f"report movements {MARCH}")
    assert [r["charge_cents"] for r in entries if r["kind"] == "discount"] == [-1300]
    assert office.data("report unbilled --at 2026-03-31")[0]["value_cents"] == 2500
    released = office.bill()
    assert office.data("report unbilled --at 2026-03-31") == []
    assert office.data("report unbilled-by-method --at 2026-03-31") == []
    assert office.data("db check-books")["findings"] == 0
    # This minimal release has no physical custody entry yet.
    assert office.data(f"report custody-gaps {MARCH}")[0]["trail"] == "no custody entry"
    office.db.execute("""INSERT INTO custody_events(id,sample_id,at,actor,action,counterparty,note)
            SELECT 'receipt',id,collected_at,'desk','received','driver',NULL
            FROM samples WHERE id IN (SELECT sample_id FROM sample_tests)""")
    for name in ("custody-gaps", "aliquot-gap", "client-turnaround-drift"):
        assert office.data(f"report {name} {MARCH}") == []
    assert office.data(f"report method-drift {MARCH}")[0]["tests"] == 1
    assert office.data(f"report price-drift {MARCH}")[0]["billed_cents"] == 2500
    assert office.data(f"report client-price-drift {MARCH}")[0]["mean_cents"] == 8500
    gap = office.data(f"report quote-price-gap {MARCH}")[0]
    assert (gap["invoiced_cents"], gap["difference_cents"]) == (23000, 0)
    assert office.data("report price-gap --at 2026-03-31")[0]["negotiated_cents"] == 13000
    assert office.data("report unbilled-trend --at 2026-03-31")[-1]["tests"] == 0
    assert office.data("report overdue --at 2026-03-31T23:59:59Z") == []
    for name in ("unbilled-age", "credit-cover", "hold-clash", "outage-clash", "stale-drafts"):
        assert office.data(f"report {name} --at 2026-03-31") == []
    office.day("2026-05-10")
    chase = "report chase --at 2026-05-10"
    before = office.data(chase)
    assert [(r["invoice"], r["days_overdue"]) for r in before] == [(second, 16), (released, 10)]
    office.run("db verify")
    assert office.data(chase) == before
    assert office.data(f"invoice show {second}")["outstanding_cents"] == 10000
    office.run(f"invoice void {released} --reason mistake")
    assert office.data("report unbilled --at 2026-05-10")[0]["value_cents"] == 2500
    assert office.data("report unbilled --at 2026-03-31") == []
    office.db.execute("UPDATE invoices SET paid_cents=1 WHERE number=?", (first,))
    assert json.loads(office.run("db check-books", refused=True))["findings"] == 1


def test_correction_guidance_and_manual_route(office: Office) -> None:
    bill = office.bill()
    office.pay(bill, "PAID", "26.25")
    office.day("2026-04-04")
    for command in (
        f"invoice void {bill} --reason error",
        f"invoice add-line {bill} --description storage --amount 40",
        f"invoice credit {bill} --amount 1 --reason error --issued-on 2026-04-04",
        f"invoice build --client NW-1 {PERIOD}",
    ):
        message = office.run(command, refused=True)
        assert "payment unapply" in message
        assert "invoice build --client NW-1" in message
        assert "invoice add-line" in message
        assert "PAID" in message
        assert "invoice correct" in message
        assert "invoice void" in message
    office.run(f"payment unapply PAID --invoice {bill} --reason error")
    office.run(f"invoice void {bill} --reason error")
    replacement = office.bill(issued=False)
    office.run(f"invoice add-line {replacement} --description storage --amount 40")
    office.run(f"invoice issue {replacement} --on 2026-04-04")
    office.run(f"payment allocate PAID --invoice {replacement} --amount 26.25")
    assert office.data(f"invoice show {replacement}")["outstanding_cents"] == 4200
    assert office.data(f"report statement --client NW-1 {MARCH}")["closing_cents"] == 0
    office.run("db check-books")


def test_advance_invoice_covers_the_released_order_once(office: Office) -> None:
    _price(office, "25")
    number = _quote(office, 1, "2026-03-20")
    office.db.execute(
        "UPDATE sample_tests SET quote_id=(SELECT quote_id FROM invoices WHERE number=?)", (number,)
    )
    assert office.data("report unbilled --at 2026-03-31") == []
    assert office.data(f"invoice bill-all {PERIOD}")[0]["status"] == "skipped"
    office.day("2026-04-02")
    office.run(f"invoice void {number} --reason error")
    assert office.data("report unbilled --at 2026-04-02")[0]["value_cents"] == 2500
    office.run(f"invoice reissue {number} --on 2026-04-02")
    assert office.data("report unbilled --at 2026-04-02") == []
    assert office.data(f"invoice bill-all {PERIOD}")[0]["status"] == "skipped"


def test_quote_cannot_bill_work_already_on_a_monthly_invoice(office: Office) -> None:
    _price(office, "25")
    quote = office.data(
        "quote create --client NW-1 --issue-date 2026-03-20 "
        "--valid-until 2027-01-01 --item IC-NO3/NO3:1"
    )["id"]
    office.run(f"quote send {quote}")
    office.run(f"quote accept {quote}")
    office.db.execute("UPDATE sample_tests SET quote_id=?", (quote,))
    number = office.bill()
    assert number in office.run(f"quote invoice {quote} --issue-date 2026-03-31", refused=True)


def test_upgrade_reads_audit_days_and_reports_missing_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Database(tmp_path / "older.db", FixedClock(desk_day.OPENING)) as db:
        versions = migrations.load_migrations()
        with monkeypatch.context() as patch:
            patch.setattr(
                migrations, "load_migrations", lambda: tuple(m for m in versions if m.version < 23)
            )
            apply_migrations(db)
        _seed(db)
        office = Office(db, monkeypatch)
        office.day("2026-04-08")
        db.execute(
            """INSERT INTO invoices(id,number,client_id,period_start,period_end,status,
           issue_date,due_date,net_cents,tax_rate_bp,tax_cents,total_cents,created_at,updated_at)
           SELECT 'old','OLD',id,'2026-03-01','2026-03-31','void','2026-03-31','2026-04-30',
           4000,500,200,4200,?,? FROM clients WHERE code='NW-1'""",
            (db.now_text(), db.now_text()),
        )
        AuditLog(db).record(
            actor="desk",
            action="invoice.void",
            entity_type="invoice",
            entity_id="old",
            before={"status": "issued"},
        )
        for ref in ("dated", "unknown"):
            db.execute(
                """INSERT INTO payments(id,reference,client_id,received_on,
                    amount_cents,method,status,created_at)
                SELECT ?,?,id,'2026-03-31',1500,'cash','reversed',?
                FROM clients WHERE code='NW-1'""",
                (ref, ref, db.now_text()),
            )
        AuditLog(db).record(
            actor="desk", action="payment.reverse", entity_type="payment", entity_id="dated"
        )
        apply_migrations(db)
        result = office.runner.invoke(
            main, ["--db", str(db.path), "--json", "report", "movements", *MARCH.split()]
        )
        assert result.exit_code == 0, result.output
        assert "1 voids or reversals lack audit" in result.stderr
        assert sorted(r["document"] for r in json.loads(result.stdout)) == ["OLD", "dated"]
        april = office.data(f"report movements {APRIL}")
        assert [(r["day"], r["charge_cents"], r["cash_cents"]) for r in april] == [
            ("2026-04-08", -4200, 0),
            ("2026-04-08", 0, -1500),
        ]
        assert db.scalar("SELECT reversed_on FROM payments WHERE id='unknown'") is None


def test_description_keeps_the_thousand_and_the_old_rate(office: Office) -> None:
    office.run("client update NW-1 --tax-bp 1000")
    number = office.bill(units=1, amount="909.09")
    office.day("2026-04-01")
    office.run("client update NW-1 --tax-bp 2000")
    change = office.data(
        f"invoice correct {number} --line 2 --description analysis --reason wording"
    )
    assert change["change_cents"] == 0
    bill = office.data(f"invoice show {number}")
    assert (bill["total_cents"], bill["tax_cents"]) == (100000, 9091)
    assert office.data(f"report movements {APRIL}") == []


def test_transfer_does_not_move_march_between_clients(office: Office) -> None:
    office.run("client add --code NW-2 --name South")
    office.receive("T", "15")
    commands = [
        f"report {name} --client NW-1 {MARCH}"
        for name in ("statement", "ledger", "audit-money", "movements")
    ]
    before = [office.run(command) for command in commands]
    office.day("2026-04-01")
    office.run("payment transfer T --to-client NW-2 --reason routing")
    assert [office.run(command) for command in commands] == before
    for code, delta in (("NW-1", -1500), ("NW-2", 1500)):
        assert office.data(f"report statement --client {code} {APRIL}")["paid_cents"] == delta
        assert office.data(f"report movements --client {code} {APRIL}")[0]["cash_cents"] == delta


def test_agreement_on_order_survives_a_list_edit(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    database.execute("UPDATE clients SET code='NW-1' WHERE id=?", (lab_setup.CLIENT,))
    office = Office(database, monkeypatch)
    office.day("2026-03-14T07:00:00")
    command = "price set --client NW-1 --name rates --from 2026-01-01 --method IC-NO3 --analyte NO3"
    office.run(command + " --amount 100 --rush-bp 500")
    test = Orders(database).order_test(
        actor="desk",
        sample_id=lab_setup._received_sample(database),
        method_analyte_id=lab_setup.METHOD_ANALYTE,
        rush=True,
    )
    office.day("2026-03-31")
    office.run(command + " --amount 130 --rush-bp 0")
    database.execute("UPDATE sample_tests SET status='released' WHERE id=?", (test.id,))
    seed_release(database, test.id)
    number = office.bill()
    assert office.data(f"invoice lines {number}")[0]["amount_cents"] == 10500
    assert office.data(f"report rush-method {MARCH}")[0]["premium_cents"] == 500
    office.day("2026-04-02")
    office.run(f"invoice void {number} --reason error")
    for name in ("matrix-mix", "analyte-mix"):
        assert office.data(f"report {name} {MARCH}")[0]["billed_cents"] == 10500
        assert office.data(f"report {name} {APRIL}")[0]["billed_cents"] == -10500
    assert office.data(f"report rush-method {MARCH}")[0]["premium_cents"] == 500
    assert office.data(f"report rush-method {APRIL}")[0]["premium_cents"] == -500


def test_every_filtered_money_report_is_independent_of_other_accounts(office: Office) -> None:
    office.run("client add --code NW-2 --name South")
    bill = office.bill()
    office.pay(bill, "BASE", "10")
    office.run(f"invoice credit {bill} --amount 1 --reason review --issued-on 2026-03-31")
    group = main.commands["report"]
    assert isinstance(group, click.Group)
    commands = []
    for report in _march_commands():
        command = group.commands[report.split()[0]]
        if any("--client" in p.opts for p in command.params if isinstance(p, click.Option)):
            commands.append("report " + report + ("" if "--client" in report else " --client NW-1"))
    assert len(commands) >= 61
    before = {command: office.run(command) for command in commands}
    quote = office.data(
        "quote create --client NW-2 --issue-date 2026-03-15 "
        "--valid-until 2027-01-01 --item IC-NO3/NO3:4"
    )["id"]
    office.run(f"quote send {quote}")
    office.run(f"quote accept {quote}")
    second = office.data(f"quote invoice {quote} --issue-date 2026-03-31")["number"]
    office.run(f"invoice issue {second}")
    office.run(f"invoice credit {second} --amount 5 --reason review --issued-on 2026-03-31")
    office.receive("OTHER", "99", client="NW-2")
    office.run(f"payment allocate OTHER --invoice {second} --amount 15")
    office.run(
        "payment refund OTHER --amount 5 --method cash --refunded-on 2026-03-31 --reason extra"
    )
    assert [cmd for cmd in commands if before[cmd] != office.run(cmd)] == []


@pytest.mark.parametrize("paid", [False, True])
def test_quoted_quantity_can_rise_first_then_fall_at_the_agreed_rate(
    office: Office, paid: bool
) -> None:
    _price(office, "100")
    bill = _quote(office, 10, "2026-03-31")
    if paid:
        office.pay(bill, "FULL", "1050")
    before = office.run(f"report statement --client NW-1 {MARCH}")
    office.day("2026-04-02")
    _price(office, "130")
    office.run("client update NW-1 --tax-bp 2000")
    change = f"invoice correct {bill} --line 1 --reason count --quantity"
    assert office.data(change + " 11")["change_cents"] == 10500
    office.day("2026-04-03")
    assert office.data(change + " 9")["change_cents"] == -21000
    assert office.run(f"report statement --client NW-1 {MARCH}") == before
    tax = office.data("report vat --from 2026-03-01 --to 2026-04-03")["totals"]
    assert (tax["net_after_credits_cents"], tax["tax_after_credits_cents"]) == (90000, 4500)
    april = office.data(f"report statement --client NW-1 {APRIL}")
    assert april["closing_cents"] == (-10500 if paid else 94500)
    if paid:
        assert office.data("payment receipt FULL")["unapplied_cents"] == 10500
    assert office.data("db check-books")["findings"] == 0
