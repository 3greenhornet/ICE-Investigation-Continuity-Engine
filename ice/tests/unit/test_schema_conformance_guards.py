"""Schema-conformance guards for every SQL-heavy centralisation module.

Generalises the 2026-12-08 drives guard (test_drives_schema_conformance)
to the remaining SQL-bearing modules named by the production-readiness
audit PR-0 item 3: case.close_case_readiness, workspace.compute_case_
pressures, cost.cost_report (+ llm_ledger row accesses), outcome_ledger.
read_outcomes_pg, action.get_pending_actions. Each parses the schema from
the migration files and validates the SQL the module emits, so an
UndefinedColumnError-class defect is caught WITHOUT a database — the same
defect class that broke compute_case_drives on every real database while
the unit suite stayed green.
"""

from __future__ import annotations

import re

from tests.unit._schema_guard import (
    check_sql_conforms,
    schema_from_migrations,
    sql_strings_of,
)


def _longest_sql(func) -> str:
    strings = sql_strings_of(func)
    assert strings, f"{func.__name__} contains no triple-quoted SQL"
    return max(strings, key=len)


def _check_subquery_shaped(sql: str, schema) -> None:
    """The drives/readiness/pressures shape: one SELECT of N scalar
    subqueries, each with its own FROM — split on the output aliases and
    validate every chunk as a single-table statement."""
    sql = re.sub(r"'[^']*'", "''", sql)
    chunks = re.split(r"\)\s*AS\s+\w+", sql)
    checked = 0
    for chunk in chunks:
        if not re.search(r"\bFROM\s+\w+", chunk):
            continue
        problems = check_sql_conforms(chunk, schema)
        checked += 1
        assert not problems, (
            f"subquery chunk references columns no migration defines "
            f"(would raise UndefinedColumnError on a real database): {problems}"
        )
    assert checked >= 3, "guard parsed too few subqueries — the guard itself broke"


def test_close_case_readiness_sql_conforms():
    from case_engine.case import close_case_readiness

    _check_subquery_shaped(_longest_sql(close_case_readiness), schema_from_migrations())


def test_compute_case_pressures_sql_conforms():
    from case_engine.workspace import compute_case_pressures

    _check_subquery_shaped(_longest_sql(compute_case_pressures), schema_from_migrations())


def test_cost_report_llm_ledger_query_conforms():
    from case_engine.cost import cost_report

    schema = schema_from_migrations()
    sql = _longest_sql(cost_report)
    problems = check_sql_conforms(sql, schema)
    assert not problems, f"cost_report SQL problems: {problems}"
    assert "llm_ledger" in sql


def test_cost_report_row_accesses_exist_in_llm_ledger():
    """SELECT * hides column names from the SQL guard; the row["..."]
    accesses in the Python body must still match the migration's columns."""
    from case_engine.cost import cost_report

    schema = schema_from_migrations()
    import inspect

    src = inspect.getsource(cost_report)
    accessed = set(re.findall(r'r\["(\w+)"\]', src))
    assert accessed, "no row accesses parsed — the guard itself broke"
    missing = sorted(c for c in accessed if c not in schema["llm_ledger"])
    assert not missing, (
        f"cost_report reads llm_ledger columns no migration defines: {missing}"
    )


def test_read_outcomes_pg_query_conforms():
    from case_engine.outcome_ledger import read_outcomes_pg

    schema = schema_from_migrations()
    import inspect

    src = inspect.getsource(read_outcomes_pg)
    # the query is assembled from fragments; validate the identifiers the
    # WHERE/ORDER clauses use: case_id, mechanism, target_key, ts
    for ident in ("case_id", "mechanism", "target_key", "ts"):
        assert re.search(rf"\b{ident}\b", src), (
            f"read_outcomes_pg no longer filters on {ident}? guard drift"
        )
    assert "outcome_ledger" in schema, "parser missed outcome_ledger table"
    for col in ("case_id", "mechanism", "target_key", "ts"):
        assert col in schema["outcome_ledger"], (
            f"outcome_ledger.{col} not defined by any migration"
        )


def test_get_pending_actions_query_conforms():
    from case_engine.action import get_pending_actions

    schema = schema_from_migrations()
    import inspect

    src = inspect.getsource(get_pending_actions)
    m = re.search(r'"(SELECT[^"]+)"', src)
    assert m, "get_pending_actions SQL not found"
    problems = check_sql_conforms(m.group(1), schema)
    assert not problems, f"get_pending_actions SQL problems: {problems}"


def test_guard_catches_a_deliberately_broken_query():
    """Guard the guard: inject a bogus column and assert it is flagged."""
    schema = schema_from_migrations()
    broken = (
        "SELECT (SELECT COUNT(*) FROM actions "
        "WHERE case_id = $1 AND fabricated_column = 'x') AS pending_actions"
    )
    problems = check_sql_conforms(broken, schema)
    assert any("fabricated_column" in p for p in problems), (
        "the conformance guard failed to flag a fabricated column"
    )
