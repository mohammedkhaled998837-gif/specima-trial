"""Monitoring sites and the permit limits that apply to them.

A site belongs to a client and carries the matrix it is monitored for; a permit
limit belongs to a site and an analyte and is effective from a date, so a limit
can be replaced without rewriting the decision that was made under the old one.
Registering them is separate work from judging a result against them, which is
what :mod:`specima.store.compliance` does.
"""

from specima.clock import format_instant, parse_date
from specima.domain.quantity import unit_from_text
from specima.errors import DuplicateError, InputError, NotFoundError, require_found
from specima.ids import new_id
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.validation import require_identifier, require_text

SITE_MATRICES = (
    "drinking_water",
    "surface_water",
    "groundwater",
    "wastewater",
    "soil",
    "sludge",
    "air",
    "waste",
)


def add_site(
    database: Database, *, actor: str, client_id: str, code: str, name: str, matrix: str
) -> str:
    """Register a monitoring site for a client."""
    if matrix not in SITE_MATRICES:
        raise InputError("unknown matrix", matrix=matrix, known=list(SITE_MATRICES))
    clean_code = require_identifier(code, "site code", minimum=1, maximum=16)
    require_found(
        database.query_one("SELECT id FROM clients WHERE id = ?", (client_id,)),
        "no such client",
        client_id=client_id,
    )
    existing = database.query_one(
        "SELECT id FROM sites WHERE client_id = ? AND code = ?", (client_id, clean_code)
    )
    if existing is not None:
        raise DuplicateError("this client already has a site with that code", code=clean_code)
    site_id = new_id("sit", clock=database.clock)
    database.execute(
        """
        INSERT INTO sites (id, client_id, code, name, matrix, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            site_id,
            client_id,
            clean_code,
            require_text(name, "site name"),
            matrix,
            format_instant(database.clock.now()),
        ),
    )
    AuditLog(database).record(
        actor=actor,
        action="site.add",
        entity_type="site",
        entity_id=site_id,
        after={"code": clean_code, "matrix": matrix},
    )
    return site_id


def add_permit_limit(
    database: Database,
    *,
    actor: str,
    site_id: str,
    analyte_code: str,
    comparison: str,
    unit: str,
    effective_from: str,
    lower: str | None = None,
    upper: str | None = None,
) -> str:
    """Record the limit that applies to one analyte at one site from a date."""
    if comparison not in {"max", "min", "range"}:
        raise InputError("unknown comparison", comparison=comparison)
    require_found(
        database.query_one("SELECT id FROM sites WHERE id = ?", (site_id,)),
        "no such site",
        site_id=site_id,
    )
    analyte = database.query_one(
        "SELECT id FROM analytes WHERE code = ?", (analyte_code.strip().upper(),)
    )
    if analyte is None:
        raise NotFoundError("no such analyte", code=analyte_code)
    if comparison in {"max", "range"} and upper is None:
        raise InputError("this limit needs an upper value", comparison=comparison)
    if comparison in {"min", "range"} and lower is None:
        raise InputError("this limit needs a lower value", comparison=comparison)
    clean_unit = unit_from_text(unit).symbol
    starts = parse_date(effective_from).isoformat()
    limit_id = new_id("prm", clock=database.clock)
    database.execute(
        """
        INSERT INTO permit_limits (
            id, site_id, analyte_id, comparison, lower_value, upper_value, unit,
            effective_from, effective_to, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
        """,
        (
            limit_id,
            site_id,
            analyte["id"],
            comparison,
            lower,
            upper,
            clean_unit,
            starts,
            format_instant(database.clock.now()),
        ),
    )
    AuditLog(database).record(
        actor=actor,
        action="permit_limit.add",
        entity_type="permit_limit",
        entity_id=limit_id,
        after={"analyte": analyte_code, "comparison": comparison, "unit": clean_unit},
    )
    return limit_id


def list_sites(database: Database, *, client_id: str | None = None) -> list[dict[str, object]]:
    """Every monitoring site, optionally for one client, with how many limits apply.

    A site is where a sample was taken, so the list carries the client it belongs to
    and the number of permit limits recorded against it: a site with a matrix and no
    limits is a site whose results cannot be judged yet, and that is the finding the
    list is read for.
    """
    rows = database.query_all(
        """
        SELECT s.id AS id, s.code AS code, s.name AS name, s.matrix AS matrix,
               c.code AS client, count(l.id) AS limits
        FROM sites s
        JOIN clients c ON c.id = s.client_id
        LEFT JOIN permit_limits l ON l.site_id = s.id
        WHERE (? IS NULL OR s.client_id = ?)
        GROUP BY s.id
        ORDER BY c.code, s.code
        """,
        (client_id, client_id),
    )
    return [
        {
            "id": row["id"],
            "client": row["client"],
            "code": row["code"],
            "name": row["name"],
            "matrix": row["matrix"],
            "limits": int(str(row["limits"])),
        }
        for row in rows
    ]


def site_limits(database: Database, *, site_id: str) -> list[dict[str, object]]:
    """Every permit limit recorded against one site, oldest first.

    The limits are returned as they were recorded, including the ones that have been
    replaced: a limit that stopped applying still explains the decision that was made
    under it, so the list carries ``effective_to`` rather than dropping the row.
    """
    rows = database.query_all(
        """
        SELECT a.code AS analyte, l.comparison AS comparison, l.lower_value AS lower_value,
               l.upper_value AS upper_value, l.unit AS unit, l.effective_from AS effective_from,
               l.effective_to AS effective_to
        FROM permit_limits l
        JOIN analytes a ON a.id = l.analyte_id
        WHERE l.site_id = ?
        ORDER BY l.effective_from, a.code
        """,
        (site_id,),
    )
    return [
        {
            "analyte": row["analyte"],
            "comparison": row["comparison"],
            "lower_value": row["lower_value"],
            "upper_value": row["upper_value"],
            "unit": row["unit"],
            "effective_from": row["effective_from"],
            "effective_to": row["effective_to"],
        }
        for row in rows
    ]


def site_by_id(database: Database, *, site_id: str) -> dict[str, object]:
    """One site, or the documented not-found error."""
    row = require_found(
        database.query_one(
            """
            SELECT s.id AS id, s.code AS code, s.name AS name, s.matrix AS matrix,
                   c.code AS client, c.name AS client_name
            FROM sites s JOIN clients c ON c.id = s.client_id
            WHERE s.id = ?
            """,
            (site_id,),
        ),
        "no such site",
        site_id=site_id,
    )
    return {
        "id": row["id"],
        "client": row["client"],
        "client_name": row["client_name"],
        "code": row["code"],
        "name": row["name"],
        "matrix": row["matrix"],
    }
