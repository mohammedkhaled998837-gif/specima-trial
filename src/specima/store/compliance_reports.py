"""Compliance reports: what was assessed, what failed, and where.

These read released results against the permit limits in force on each sample's
collection date, and summarise by client, by site and by month. The judgement
itself lives in :mod:`specima.store.compliance`; this module only counts it.
"""

from typing import Any

from specima.errors import require_found
from specima.store.base import Database
from specima.store.clients import Client, ClientRepository
from specima.store.compliance import evaluate_sample
from specima.store.reports import window


def _tally(database: Database, samples: list[tuple[str, str]]) -> dict[str, Any]:
    """Judge the samples and count the verdicts, keeping the failures themselves."""
    counts = {"pass": 0, "exceed": 0, "below_minimum": 0, "indeterminate": 0}
    exceedances: list[dict[str, Any]] = []
    assessed = 0
    for sample_id, code in samples:
        for verdict in evaluate_sample(database, sample_id):
            assessed += 1
            counts[verdict.verdict] = counts.get(verdict.verdict, 0) + 1
            if verdict.is_failure:
                entry = verdict.as_dict()
                entry["sample"] = code
                exceedances.append(entry)
    return {
        "assessed": assessed,
        "passed": counts["pass"],
        "failed": counts["exceed"] + counts["below_minimum"],
        "indeterminate": counts["indeterminate"],
        "exceedances": exceedances,
    }


def _judge(
    database: Database, *, client_id: str, start: str, end: str, site_id: str | None = None
) -> dict[str, Any]:
    """Judge every released result in a window, optionally for one site."""
    site_filter = ""
    parameters: list[object] = [client_id, start, end]
    if site_id is not None:
        site_filter = " AND site_id = ?"
        parameters.append(site_id)
    samples = database.query_all(
        f"""
        SELECT id, code FROM samples
        WHERE client_id = ? AND collected_at >= ? AND collected_at < ?{site_filter}
        ORDER BY collected_at, code
        """,
        tuple(parameters),
    )
    return {"samples": len(samples), **_tally(database, [(s["id"], s["code"]) for s in samples])}


def _client(database: Database, client_code: str) -> Client:
    return ClientRepository(database).by_code_or_fail(client_code)


def compliance_summary(
    database: Database,
    *,
    client_code: str,
    since: str,
    until: str,
    site_code: str | None = None,
) -> dict[str, Any]:
    """What the client's released results said about their permit limits.

    A monitoring round is judged sample by sample, because the limit that
    applies is the one in force on the day that sample was collected. The
    summary counts what was assessed and lists every result that failed, so a
    client report can be assembled without re-reading each sample.
    """
    start, end = window(since, until)
    client = _client(database, client_code)
    site_id = None
    site_name = None
    if site_code is not None:
        site = require_found(
            database.query_one(
                "SELECT id, code FROM sites WHERE client_id = ? AND code = ?",
                (client.id, site_code.strip().upper()),
            ),
            "no such site for this client",
            code=site_code,
        )
        site_id = site["id"]
        site_name = site["code"]
    judged = _judge(database, client_id=client.id, start=start, end=end, site_id=site_id)
    return {"client": client.code, "site": site_name, "from": start, "to": end, **judged}


def sites_summary(
    database: Database, *, client_code: str, since: str, until: str
) -> list[dict[str, Any]]:
    """One line per monitoring site: how much was assessed and what failed.

    A client with several sites asks the same question about each of them, and a
    regulator asks which site the exceedances came from. One pass over the sites
    answers both without a report per site.
    """
    start, end = window(since, until)
    client = _client(database, client_code)
    sites = database.query_all(
        "SELECT id, code, name FROM sites WHERE client_id = ? ORDER BY code", (client.id,)
    )
    rows: list[dict[str, Any]] = []
    for site in sites:
        judged = _judge(database, client_id=client.id, start=start, end=end, site_id=site["id"])
        rows.append(
            {
                "site": site["code"],
                "name": site["name"],
                "samples": judged["samples"],
                "assessed": judged["assessed"],
                "passed": judged["passed"],
                "failed": judged["failed"],
                "indeterminate": judged["indeterminate"],
            }
        )
    return rows


def compliance_trend(
    database: Database, *, client_code: str, since: str, until: str
) -> list[dict[str, Any]]:
    """Per site and per month: how many results were assessed and how many failed.

    A single exceedance is an incident; the same site over the limit month after
    month is a finding, and that is the shape a regulator reads. Months with no
    samples are left out rather than reported as zero, because a month without
    monitoring is not a month that passed.
    """
    start, end = window(since, until)
    client = _client(database, client_code)
    rows = database.query_all(
        """
        SELECT s.id AS site_id, s.code AS site, substr(sm.collected_at, 1, 7) AS month,
               sm.id AS sample_id, sm.code AS code
        FROM samples sm
        JOIN sites s ON s.id = sm.site_id
        WHERE sm.client_id = ? AND sm.collected_at >= ? AND sm.collected_at < ?
        ORDER BY s.code, month, sm.collected_at
        """,
        (client.id, start, end),
    )
    grouped: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for row in rows:
        grouped.setdefault((row["site"], row["month"]), []).append((row["sample_id"], row["code"]))
    trend: list[dict[str, Any]] = []
    for (site, month), samples in sorted(grouped.items()):
        tally = _tally(database, samples)
        trend.append(
            {
                "site": site,
                "month": month,
                "samples": len(samples),
                "assessed": tally["assessed"],
                "passed": tally["passed"],
                "failed": tally["failed"],
                "indeterminate": tally["indeterminate"],
            }
        )
    return trend


def control_summary(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """How each control material performed in a window.

    The bench reads this the way a quality manager does: a material that is
    always passing is doing its job, a material that warns often is drifting, and
    a material that failed is a run that could not be released. The count of
    failures is the number that matters, so it is carried per material with the
    last rule that fired.
    """
    start, end = window(since, until)
    rows = database.query_all(
        """
        SELECT m.code AS material, m.lot AS lot, m.level AS level,
               count(*) AS controls,
               sum(CASE WHEN q.verdict = 'pass' THEN 1 ELSE 0 END) AS passed,
               sum(CASE WHEN q.verdict = 'warn' THEN 1 ELSE 0 END) AS warned,
               sum(CASE WHEN q.verdict = 'fail' THEN 1 ELSE 0 END) AS failed,
               max(q.entered_at) AS last_at
        FROM qc_results q
        JOIN qc_materials m ON m.id = q.qc_material_id
        WHERE q.entered_at >= ? AND q.entered_at < ?
        GROUP BY m.id
        ORDER BY m.code
        """,
        (start, end),
    )
    summary: list[dict[str, Any]] = []
    for row in rows:
        last_rule = database.query_one(
            """
            SELECT rule FROM qc_results
            WHERE qc_material_id = (SELECT id FROM qc_materials WHERE code = ?)
            ORDER BY entered_at DESC, rowid DESC
            LIMIT 1
            """,
            (row["material"],),
        )
        summary.append(
            {
                "material": row["material"],
                "lot": row["lot"],
                "level": row["level"],
                "controls": int(row["controls"]),
                "passed": int(row["passed"]),
                "warned": int(row["warned"]),
                "failed": int(row["failed"]),
                "last_at": row["last_at"],
                "last_rule": None if last_rule is None else last_rule["rule"],
            }
        )
    return summary
