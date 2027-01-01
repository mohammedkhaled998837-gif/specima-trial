"""What each method is missing before it can be run and billed.

A method is a row in the catalogue, an analyte list, an instrument it runs on, a control material
whose limits gate its runs and a price for each analyte. Each of those is set up separately, and a
method that is missing one of them looks perfectly normal in the catalogue until somebody orders a
test on it: the run has nowhere to go, the controls cannot judge it, or the invoice carries a zero.

Each row is a method with the analytes it covers, the instrument it is bound to, how many of its
analytes have a control limit to judge a run against, and how many are priced at nothing. The
methods with the most gaps come first, so the list opens on the setup work, not the healthy
catalogue.
"""

from typing import Any

from specima.store.base import Database

READINESS_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           i.code AS instrument,
           i.status AS instrument_status,
           count(ma.id) AS analytes,
           sum(CASE WHEN cl.method_analyte_id IS NOT NULL THEN 1 ELSE 0 END) AS guarded,
           sum(CASE WHEN ma.price_cents = 0 THEN 1 ELSE 0 END) AS unpriced
    FROM methods m
    LEFT JOIN instruments i ON i.id = m.instrument_id
    LEFT JOIN method_analytes ma ON ma.method_id = m.id
    LEFT JOIN (
        SELECT DISTINCT method_analyte_id FROM control_limits
        WHERE substr(effective_from, 1, 10) <= ?
    ) cl ON cl.method_analyte_id = ma.id
    GROUP BY m.id
    ORDER BY m.code
"""


def method_readiness(database: Database) -> list[dict[str, Any]]:
    """Per method: the analytes, the instrument, the guarded analytes and the unpriced ones."""
    rows: list[dict[str, Any]] = []
    for row in database.query_all(READINESS_SQL, (database.now_text()[:10],)):
        analytes = int(str(row["analytes"] or 0))
        guarded = int(str(row["guarded"] or 0))
        unpriced = int(str(row["unpriced"] or 0))
        instrument = row["instrument"]
        gaps = (analytes - guarded) + unpriced + (1 if instrument is None else 0)
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "instrument": str(instrument) if instrument is not None else "-",
                "analytes": analytes,
                "guarded": guarded,
                "unguarded": analytes - guarded,
                "unpriced": unpriced,
                "gaps": gaps,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["gaps"]), str(item["method"])))
