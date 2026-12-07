"""The six-drive maintenance SQL must only reference columns that exist.

Regression guard for the 2026-12-08 fresh-database finding: the
evidence-age subquery used ``evidence.created_at`` — a column that does
not exist (evidence records ``recorded_at`` / ``observed_at``). On every
real database ``compute_case_drives`` crashed with UndefinedColumnError,
which the unit suite could not see (the pool is mocked there) and the
authoring session's run masked. This test parses the schema from the
migration files and validates every column the drives SQL touches,
table by subquery, so the mismatch is caught WITHOUT a database — the
guard runs wherever the unit suite runs.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "db" / "migrations"

# Lines inside CREATE TABLE that are constraints, not column definitions
_NOT_COLUMNS = {
    "PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT", "EXCLUDE",
    "REFERENCES", "CREATE", ")", "(", "--",
}

_SQL_WORDS = {
    "select", "count", "from", "where", "and", "or", "not", "is", "null",
    "in", "coalesce", "max", "min", "extract", "epoch", "now", "interval",
    "as", "desc", "asc", "limit", "any", "all", "distinct", "text", "true",
    "false", "days", "interval",
}


def _schema_from_migrations() -> dict[str, set[str]]:
    """table -> set of columns, from CREATE TABLE + ALTER TABLE ADD COLUMN."""
    schema: dict[str, set[str]] = {}
    files = sorted(p for p in _MIGRATIONS_DIR.glob("*.sql"))
    assert files, f"no migrations found at {_MIGRATIONS_DIR}"
    for path in files:
        sql = path.read_text(encoding="utf-8")
        for m in re.finditer(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s*\((.*?)\);",
            sql, re.IGNORECASE | re.DOTALL,
        ):
            table, body = m.group(1).lower(), m.group(2)
            cols = schema.setdefault(table, set())
            for line in body.splitlines():
                token = line.strip().split()
                if not token:
                    continue
                first = token[0].strip('"').upper()
                if first in _NOT_COLUMNS or first.startswith("--"):
                    continue
                cols.add(token[0].strip('"').lower())
        for m in re.finditer(
            r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(\w+)\s+ADD\s+COLUMN\s+"
            r"(?:IF\s+NOT\s+EXISTS\s+)?(\w+)",
            sql, re.IGNORECASE,
        ):
            schema.setdefault(m.group(1).lower(), set()).add(
                m.group(2).strip('"').lower()
            )
    return schema


def _drives_sql() -> str:
    from case_engine import drives

    src = inspect.getsource(drives.compute_case_drives)
    strings = re.findall(r'"""(.*?)"""', src, re.DOTALL)
    sql_strings = [s for s in strings if re.search(r"\bSELECT\b", s)]
    assert sql_strings, "compute_case_drives contains no triple-quoted SQL"
    return max(sql_strings, key=len)  # the SQL body, not a doc fragment


def test_drives_sql_references_only_existing_columns():
    schema = _schema_from_migrations()
    sql = _drives_sql()
    # strip quoted literals ('7 days', 'active', ...) and SQL line comments
    sql = re.sub(r"'[^']*'", "''", sql)
    sql = re.sub(r"--[^\n]*", "", sql)

    # each output alias closes one subquery: split on them
    chunks = re.split(r"\)\s*AS\s+\w+", sql)
    checked = 0
    missing: list[str] = []
    for chunk in chunks:
        tmatch = re.search(r"\bFROM\s+(\w+)", chunk)
        if not tmatch:
            continue
        table = tmatch.group(1).lower()
        assert table in schema, f"drives SQL reads unknown table {table}"
        for tok in re.findall(r"\b([a-z_][a-z0-9_]*)\b", chunk):
            if tok in _SQL_WORDS or tok == table or tok in schema[table]:
                continue
            missing.append(f"{table}.{tok}")
            checked += 1
        checked += 1
    assert checked > 1, "no subqueries parsed — the guard itself is broken"
    assert not missing, (
        "compute_case_drives references columns that no migration defines "
        "(would raise UndefinedColumnError on a real database): "
        f"{sorted(set(missing))}"
    )


def test_schema_parser_finds_the_tables_the_drives_query_needs():
    """Guard the guard: the parser must see the tables the query uses,
    with the columns the 2026-12-08 fix relies on."""
    schema = _schema_from_migrations()
    for table in ("evidence", "actions", "project_goals",
                  "investigation_threads", "information_gaps"):
        assert table in schema, f"parser missed table {table}"
    assert "recorded_at" in schema["evidence"]
    assert "created_at" in schema["actions"]
    assert "updated_at" in schema["project_goals"]
    assert "last_progress_at" in schema["investigation_threads"]
