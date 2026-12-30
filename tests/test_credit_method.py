"""Which methods the credit notes came back from."""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.credit_method import credit_method
from specima.store.db import Database


def _sample(database: Database, code: str) -> str:
    stamp = "2026-03-14T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES (?, ?, ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (f"s-{code}", code, CLIENT, stamp, stamp, stamp, stamp),
    )
    return f"s-{code}"


def _invoice_with_line(database: Database, test_id: str) -> str:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-cm', 'INV-CM', ?, '2026-03-01', '2026-03-31', 'issued', '2026-04-01',
                  '2026-05-01', 2500, 0, 0, 2500, 0, ?, ?)
        """,
        (CLIENT, "2026-04-01T00:00:00Z", "2026-04-01T00:00:00Z"),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-cm', 'inv-cm', 1, 'test', 'Nitrate', ?, 1, 2500, 2500)
        """,
        (test_id,),
    )
    return "inl-cm"


def _credit(database: Database, number: str, line_id: str | None, amount: int) -> None:
    database.execute(
        """
        INSERT INTO credit_notes (id, number, invoice_id, reason, amount_cents, issued_on,
                                  created_at, invoice_line_id)
        VALUES (?, ?, 'inv-cm', 'result corrected', ?, '2026-04-10', '2026-04-10T00:00:00Z', ?)
        """,
        (f"cn-{number}", number, amount, line_id),
    )


def test_a_credit_naming_a_line_is_attributed_to_its_method(database: Database) -> None:
    sample = _sample(database, "S-CM1")
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents)
        VALUES ('t-cm1', ?, ?, 'released', '2026-03-14T08:00:00Z', '2026-03-16T08:00:00Z', 2500)
        """,
        (sample, METHOD_ANALYTE),
    )
    line = _invoice_with_line(database, "t-cm1")
    _credit(database, "CN-1", line, 2500)
    _credit(database, "CN-2", None, 1000)
    rows = credit_method(database, since="2026-04-01", until="2026-04-30")
    assert [row["method"] for row in rows] == ["IC-NO3", "(no line)"]
    assert rows[0]["credited_cents"] == 2500
    assert rows[0]["share_bp"] == 7142
    assert rows[1]["credits"] == 1


def test_a_window_with_no_credit_is_empty(database: Database) -> None:
    assert credit_method(database, since="2026-08-01", until="2026-08-31") == []
