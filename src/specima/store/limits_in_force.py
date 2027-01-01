"""Which control limits judge a control result: the ones in force on the day it was entered.

A laboratory enters next month's limits before the month begins, and last month's results stay
judged by last month's limits. The bench, the run verdict and the control chart all read the same
rule here, so they can't disagree about a point.
"""

# The id of the limits for the control result aliased ``q``.
LIMITS_OF_RESULT = """(
    SELECT x.id FROM control_limits x
    WHERE x.qc_material_id = q.qc_material_id
      AND x.method_analyte_id = q.method_analyte_id
      AND substr(x.effective_from, 1, 10) <= substr(q.entered_at, 1, 10)
    ORDER BY x.effective_from DESC, x.created_at DESC
    LIMIT 1
)"""
