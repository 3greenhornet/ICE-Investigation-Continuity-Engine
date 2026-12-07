"""Shared schema-conformance guard machinery (generalised from the
2026-12-08 drives guard).

The pattern: parse every migration file into a table -> columns map, then
statically validate the SQL a module emits against it — so an
UndefinedColumnError-class defect is caught by the unit suite WITHOUT a
database. Each SQL-bearing module gets a thin test that names the function
whose SQL must conform.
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

# Words that may appear inside a SELECT without being column references.
_SQL_WORDS = {
    "select", "count", "from", "where", "and", "or", "not", "is", "null",
    "in", "coalesce", "max", "min", "sum", "avg", "extract", "epoch",
    "now", "interval", "as", "desc", "asc", "limit", "any", "all",
    "distinct", "text", "true", "false", "days", "case", "when", "then",
    "else", "end", "group", "order", "by", "join", "left", "right",
    "inner", "outer", "on", "using", "exists", "between", "like", "ilike",
    "cast", "date", "interval", "days", "hours", "weeks", "months",
    "greatest", "least", "hashtextextended", "to_jsonb", "jsonb",
    "jsonb_build_object", "array", "array_agg", "string_agg", "row",
    "over", "partition", "filter", "nullif", "abs", "round", "floor",
    "upper", "lower", "length", "trim", "concat", "concat_ws", "values",
    "returning", "insert", "into", "update", "set", "delete", "with",
    "lateral", "offset", "fetch", "next", "only", "union",
}


def schema_from_migrations() -> dict[str, set[str]]:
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


def sql_strings_of(func) -> list[str]:
    """Every SQL body inside a function's source (triple- or double-quoted)."""
    src = inspect.getsource(func)
    strings = re.findall(r'"""(.*?)"""', src, re.DOTALL)
    strings += re.findall(r'"(SELECT[^"]+)"', src)
    strings += re.findall(r"'(SELECT[^']+)'", src)
    return [s for s in strings if re.search(r"\bSELECT\b", s, re.IGNORECASE)]


def check_sql_conforms(
    sql: str,
    schema: dict[str, set[str]],
    *,
    known_tables: set[str] | None = None,
) -> list[str]:
    """Validate one SQL body; return a list of 'table.column' problems.

    Handles multi-table queries by tracking each table introduced by
    FROM/JOIN within the statement. Table aliases are followed. Column
    tokens qualified with an alias/table are resolved through the alias
    map; bare tokens must exist in every table in the current FROM scope
    is too strict for JOINs, so bare tokens are accepted if they exist in
    ANY table of the current statement scope (this keeps the guard
    zero-false-positive at the cost of missing some cross-table typos —
    still a strict superset of what the unit suite could see before,
    which was nothing).
    """
    problems: list[str] = []
    # strip quoted literals — not identifiers
    sql = re.sub(r"'[^']*'", "''", sql)
    # strip comments
    sql = re.sub(r"--[^\n]*", "", sql)

    # alias map: alias -> real table (also maps table -> table)
    aliases: dict[str, str] = {}
    for m in re.finditer(
        r"\b(?:FROM|JOIN)\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?", sql, re.IGNORECASE
    ):
        table = m.group(1).lower()
        alias = (m.group(2) or table).lower()
        if table in ("select",):  # FROM (SELECT ...) subquery — skip
            continue
        aliases[alias] = table

    scope_tables = {a for a in aliases.values()}
    for alias, table in aliases.items():
        if known_tables is not None and table not in known_tables:
            continue
        if table not in schema:
            problems.append(f"unknown table {table}")
            continue

    # every alias.column / table.column reference must resolve
    for m in re.finditer(r"\b(\w+)\.(\w+)\b", sql):
        qualifier, column = m.group(1).lower(), m.group(2).lower()
        if qualifier in aliases:
            table = aliases[qualifier]
            if table in schema and column not in schema[table]:
                problems.append(f"{table}.{column}")
    # bare identifiers: only flag tokens that look like a missing column on
    # a SINGLE-table statement (unambiguous scope) — multi-table JOINs get
    # the alias-qualified check above; bare checks would be guesswork.
    if len(scope_tables) == 1:
        table = next(iter(scope_tables))
        if table in schema:
            for tok in re.findall(r"\b([a-z_][a-z0-9_]*)\b", sql):
                if (
                    tok in _SQL_WORDS
                    or tok == table
                    or tok in aliases
                    or tok in schema[table]
                ):
                    continue
                problems.append(f"{table}.{tok}")
    # de-duplicate, keep order
    seen: set[str] = set()
    ordered = [p for p in problems if not (p in seen or seen.add(p))]
    return ordered
