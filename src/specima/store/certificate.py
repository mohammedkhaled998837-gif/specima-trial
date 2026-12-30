"""The certificate of analysis: what a client receives for one sample.

A certificate is the document the laboratory stands behind. It carries only
released results: a value that is entered, or verified, or under amendment is not
a result the laboratory is prepared to defend, and a certificate that carries one
is worse than no certificate.

Every row is a released result judged against the permit limit that was in force
on the day the sample was collected, which is the same judgement
:func:`specima.store.compliance.evaluate_sample` makes for the compliance report.
There is one such judgement in the codebase, so the certificate and the report
cannot disagree about whether a sample passed.
"""

from typing import Any

from specima.errors import require_found
from specima.store.base import Database
from specima.store.compliance import evaluate_sample

COLUMNS = (
    "analyte",
    "method",
    "value",
    "unit",
    "qualifier",
    "limit",
    "verdict",
    "verified_by",
    "verified_at",
)


def custody_note(database: Database, *, sample_id: str) -> str:
    """Whether the certificate's sample has a receipt on its chain.

    A client receives the certificate and the laboratory stands behind it, so the
    document says what the chain shows: ``received`` when a receipt is recorded,
    ``no receipt recorded`` when the trail exists without one, and ``no custody
    entry`` when nothing was written at all. The certificate does not refuse in
    either case - the result is already released - but it does not pretend the
    evidence is complete either.
    """
    row = database.query_one(
        """
        SELECT count(*) AS events,
               coalesce(sum(CASE WHEN action = 'received' THEN 1 ELSE 0 END), 0) AS receipts
        FROM custody_events
        WHERE sample_id = ?
        """,
        (sample_id,),
    )
    if row is None or int(row["events"]) == 0:
        return "no custody entry"
    return "received" if int(row["receipts"]) > 0 else "no receipt recorded"


def sample_certificate(database: Database, *, sample_code: str) -> dict[str, Any]:
    """The header of one sample and the released results it certifies."""
    sample = require_found(
        database.query_one(
            """
            SELECT s.id AS id, s.code AS code, s.matrix AS matrix,
                   s.collected_at AS collected_at, s.status AS status,
                   c.code AS client, c.name AS client_name, sit.code AS site
            FROM samples s
            JOIN clients c ON c.id = s.client_id
            LEFT JOIN sites sit ON sit.id = s.site_id
            WHERE s.code = ?
            """,
            (sample_code.strip().upper(),),
        ),
        "no such sample",
        code=sample_code,
    )
    verdicts = {item.sample_test_id: item for item in evaluate_sample(database, str(sample["id"]))}
    rows = database.query_all(
        """
        SELECT st.id AS sample_test_id, a.code AS analyte, a.name AS analyte_name,
               m.code AS method, r.value AS value, r.qualifier AS qualifier,
               ma.unit AS unit, r.verified_by AS verified_by, r.verified_at AS verified_at
        FROM results r
        JOIN sample_tests st ON st.id = r.sample_test_id
        JOIN method_analytes ma ON ma.id = st.method_analyte_id
        JOIN analytes a ON a.id = ma.analyte_id
        JOIN methods m ON m.id = ma.method_id
        WHERE st.sample_id = ? AND r.status = 'released'
        ORDER BY a.code, m.code
        """,
        (sample["id"],),
    )
    lines = [
        {
            "analyte": row["analyte"],
            "analyte_name": row["analyte_name"],
            "method": row["method"],
            "value": str(row["value"]),
            "unit": row["unit"],
            "qualifier": row["qualifier"],
            "limit": verdicts[str(row["sample_test_id"])].limit_text
            if str(row["sample_test_id"]) in verdicts
            else "not assessed",
            "verdict": verdicts[str(row["sample_test_id"])].verdict
            if str(row["sample_test_id"]) in verdicts
            else "not_assessed",
            "verified_by": row["verified_by"] or "",
            "verified_at": row["verified_at"] or "",
        }
        for row in rows
    ]
    return {
        "sample": sample["code"],
        "custody": custody_note(database, sample_id=str(sample["id"])),
        "client": sample["client"],
        "client_name": sample["client_name"],
        "site": sample["site"] or "",
        "matrix": sample["matrix"],
        "collected_at": sample["collected_at"],
        "status": sample["status"],
        "results": lines,
    }
