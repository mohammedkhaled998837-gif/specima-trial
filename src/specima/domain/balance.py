"""The one rule for what an invoice still owes.

A laboratory that bills work and credits some of it back has one question to
answer, and it must answer it the same way in every place: the invoice record,
the allocation check, the credit note, the aging report, the revenue report and
the CSV export.

    balance = total - paid - credited        (and zero once the invoice is void)

This module is that answer. Nothing else in the codebase subtracts paid and
credited from a total: a second copy of the arithmetic is how a laboratory ends
up with two numbers for the same invoice, and the wrong one is always the one the
client sees.

A credit note reduces the balance without pretending cash arrived; the invoice's
total stays what it was issued for, so ``total = net + tax`` keeps holding and
the tax a credit reverses stays visible.
"""

from specima.records import record

VOID = "void"
DRAFT = "draft"
SETTLED = ("paid", "void")
OPEN = ("issued", "part_paid")


def outstanding_cents(
    *, total_cents: int, paid_cents: int, credited_cents: int, voided: bool = False
) -> int:
    """What is still owed on an invoice: total, less what came in, less credits."""
    if voided:
        return 0
    return max(0, total_cents - paid_cents - credited_cents)


def is_open(status: str) -> bool:
    """Whether an invoice with this status is still expected to take money."""
    return status in OPEN


def next_status(current: str, *, total_cents: int, paid_cents: int, credited_cents: int) -> str:
    """The status the money implies, for an invoice that is not draft or closed.

    ``paid`` means the invoice is settled, by cash, by credit, or by both. A
    fully credited invoice is settled: leaving it ``issued`` is what makes a
    written-off invoice keep showing up in the receivables report.
    """
    if current in SETTLED or current == DRAFT:
        return current
    settled = paid_cents + credited_cents
    if settled >= total_cents:
        return "paid"
    if settled > 0:
        return "part_paid"
    return "issued"


def status_after_money(
    current: str, *, total_cents: int, paid_cents: int, credited_cents: int
) -> str:
    """The status the money implies, as one call for the callers that hold totals."""
    return next_status(
        current,
        total_cents=total_cents,
        paid_cents=paid_cents,
        credited_cents=credited_cents,
    )


def split_tax(amount_cents: int, tax_rate_bp: int) -> tuple[int, int]:
    """Split a gross amount into net and tax at the invoice's rate.

    A credit note reverses a gross amount; the tax it reverses is the part the
    invoice added, so the split is the exact inverse of the rate applied when the
    invoice was built: ``net + tax == amount`` always, with no cent lost to
    rounding.
    """
    if amount_cents <= 0:
        raise ValueError("an amount to split must be positive")
    if not 0 <= tax_rate_bp <= 10000:
        raise ValueError("a tax rate must be between 0 and 10000 basis points")
    denominator = 10000 + tax_rate_bp
    net = (amount_cents * 10000 + denominator // 2) // denominator
    return net, amount_cents - net


@record
class Balance:
    """One invoice's money, in the only shape the rest of the code asks for."""

    total_cents: int
    paid_cents: int
    credited_cents: int
    status: str

    @property
    def voided(self) -> bool:
        return self.status == VOID

    @property
    def outstanding_cents(self) -> int:
        if self.status == DRAFT:
            return 0
        return outstanding_cents(
            total_cents=self.total_cents,
            paid_cents=self.paid_cents,
            credited_cents=self.credited_cents,
            voided=self.voided,
        )

    @property
    def settled_cents(self) -> int:
        return self.paid_cents + self.credited_cents

    @property
    def is_settled(self) -> bool:
        return self.voided or self.settled_cents >= self.total_cents

    def status_after(self, *, current: str) -> str:
        return next_status(
            current,
            total_cents=self.total_cents,
            paid_cents=self.paid_cents,
            credited_cents=self.credited_cents,
        )
