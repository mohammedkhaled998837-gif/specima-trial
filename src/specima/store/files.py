"""The delimited files Specima reads and writes.

A laboratory takes results in from instrument software, sends results out to
clients, and hands invoices to its accountant. All three are the same shape of
file, so they live in one module: the result import (a savepoint per row, the
refused rows reported by line), the result export in the columns the import
accepts, and the invoice export with the amounts in cents.
"""

import csv
import io
from collections.abc import Mapping, Sequence
from typing import Any

from specima.clock import parse_date
from specima.domain.balance import Balance
from specima.errors import InputError
from specima.store.base import Database
from specima.store.clients import ClientRepository
from specima.store.importer import ImportSummary, read_rows, run_rows
from specima.store.results import ResultRepository
from specima.store.samples import SampleRepository
from specima.store.testing import TestRepository

REQUIRED_COLUMNS = ("sample", "analyte", "value")
RESULT_COLUMNS = (
    "sample",
    "analyte",
    "value",
    "qualifier",
    "unit",
    "status",
    "released_at",
    "comment",
)


def import_results(database: Database, *, actor: str, text: str) -> ImportSummary:
    """Enter every valid row, reporting the rows that could not be used."""
    samples = SampleRepository(database)
    tests = TestRepository(database)
    results = ResultRepository(database)

    def handle(row: dict[str, str]) -> str:
        sample_code = (row.get("sample") or "").strip().upper()
        sample = samples.by_code(sample_code)
        if sample is None:
            raise InputError("unknown sample code", sample=sample_code)
        test = tests.test_for_analyte(sample.id, row.get("analyte") or "")
        if test is None:
            raise InputError(
                "no ordered test for that analyte on this sample",
                analyte=(row.get("analyte") or "").strip(),
            )
        result = results.enter_result(
            actor=actor,
            test_id=test.id,
            value=(row.get("value") or "").strip(),
            qualifier=(row.get("qualifier") or "none").strip().lower() or "none",
            comment=(row.get("comment") or "").strip() or None,
        )
        return f"{sample_code}/{result.value}"

    def label(row: dict[str, str]) -> str:
        sample_code = (row.get("sample") or "").strip().upper()
        analyte = (row.get("analyte") or "").strip().upper()
        return f"{sample_code}/{analyte}"

    return run_rows(database, read_rows(text, REQUIRED_COLUMNS), label=label, handle=handle)


def sample_results(database: Database, *, sample_code: str) -> list[dict[str, Any]]:
    """Every result on one sample, in the column order the import accepts."""
    sample = SampleRepository(database).by_code(sample_code)
    if sample is None:
        raise InputError("unknown sample code", sample=sample_code)
    rows = database.query_all(
        """
        SELECT sm.code AS sample, a.code AS analyte, r.value AS value,
               r.qualifier AS qualifier, ma.unit AS unit, r.status AS status,
               r.verified_at AS released_at, r.comment AS comment
        FROM results r
        JOIN sample_tests st ON st.id = r.sample_test_id
        JOIN samples sm ON sm.id = st.sample_id
        JOIN method_analytes ma ON ma.id = st.method_analyte_id
        JOIN analytes a ON a.id = ma.analyte_id
        WHERE st.sample_id = ?
        ORDER BY a.code
        """,
        (sample.id,),
    )
    return [
        {
            "sample": row["sample"],
            "analyte": row["analyte"],
            "value": "" if row["value"] is None else row["value"],
            "qualifier": row["qualifier"],
            "unit": row["unit"],
            "status": row["status"],
            "released_at": row["released_at"] or "",
            "comment": row["comment"] or "",
        }
        for row in rows
    ]


def as_csv(rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> str:
    """Render rows as a delimited file with a header row, in the given columns."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


INVOICE_COLUMNS = (
    "number",
    "client",
    "status",
    "period_start",
    "period_end",
    "issue_date",
    "due_date",
    "net_cents",
    "tax_cents",
    "total_cents",
    "paid_cents",
    "credited_cents",
    "outstanding_cents",
)


def invoice_rows(
    database: Database, *, client_code: str | None = None, since: str | None = None
) -> list[dict[str, Any]]:
    """Invoices in the export shape, newest first, optionally for one client."""
    clauses: list[str] = []
    parameters: list[object] = []
    if client_code is not None:
        client = ClientRepository(database).by_code(client_code)
        if client is None:
            raise InputError("unknown client code", client=client_code)
        clauses.append("i.client_id = ?")
        parameters.append(client.id)
    if since is not None:
        clauses.append("i.issue_date >= ?")
        parameters.append(parse_date(since[:10]).isoformat())
    where = "" if not clauses else " WHERE " + " AND ".join(clauses)
    rows = database.query_all(
        f"""
        SELECT i.number AS number, c.code AS client, i.status AS status,
               i.period_start AS period_start, i.period_end AS period_end,
               i.issue_date AS issue_date, i.due_date AS due_date,
               i.net_cents AS net_cents, i.tax_cents AS tax_cents,
               i.total_cents AS total_cents, i.paid_cents AS paid_cents,
               i.credited_cents AS credited_cents
        FROM invoices i
        JOIN clients c ON c.id = i.client_id{where}
        ORDER BY i.issue_date DESC, i.number DESC
        """,
        tuple(parameters),
    )
    return [
        {
            "number": row["number"],
            "client": row["client"],
            "status": row["status"],
            "period_start": row["period_start"],
            "period_end": row["period_end"],
            "issue_date": row["issue_date"],
            "due_date": row["due_date"],
            "net_cents": row["net_cents"],
            "tax_cents": row["tax_cents"],
            "total_cents": row["total_cents"],
            "paid_cents": row["paid_cents"],
            "credited_cents": row["credited_cents"],
            "outstanding_cents": Balance(
                status=str(row["status"]),
                total_cents=int(row["total_cents"]),
                paid_cents=int(row["paid_cents"]),
                credited_cents=int(row["credited_cents"]),
            ).outstanding_cents,
        }
        for row in rows
    ]
