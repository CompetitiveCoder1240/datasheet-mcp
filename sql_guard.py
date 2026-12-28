"""Step 3: AST-based SQL validation and row-limit enforcement using sqlglot."""

from __future__ import annotations

import sqlglot
from sqlglot import exp

# Functions that read files, environment variables, or external resources.
BLOCKED_FUNCTIONS = {
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "read_json",
    "read_json_auto",
    "read_ndjson",
    "read_ndjson_auto",
    "read_text",
    "read_blob",
    "parquet_scan",
    "sqlite_scan",
    "sqlite_attach",
    "postgres_scan",
    "mysql_scan",
    "glob",
    "getenv",
    "current_setting",
}

# Expression types that must never appear anywhere in the AST.
BLOCKED_EXPRESSIONS = (
    exp.Drop,
    exp.Delete,
    exp.Insert,
    exp.Update,
    exp.Create,
    exp.Alter,
    exp.Command,
    exp.Copy,
    exp.Into,
    exp.Set,
    exp.Pragma,
    exp.Attach,
    exp.Detach,
)


class SQLSecurityError(ValueError):
    """Raised when an LLM-generated SQL query violates safety rules."""


def validate_and_limit_sql(sql: str, max_rows: int = 100) -> str:
    """
    Parse SQL into a DuckDB AST, enforce read-only SELECT/UNION rules,
    block dangerous functions/nodes, and cap the returned row count.
    """
    if not sql or not sql.strip():
        raise SQLSecurityError("SQL query cannot be empty.")

    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except sqlglot.errors.ParseError as exc:
        raise SQLSecurityError(f"Invalid SQL syntax: {exc}") from exc

    # 1. Block multi-statement payloads (e.g., "SELECT 1; DROP TABLE x;")
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise SQLSecurityError("Only a single SQL statement is allowed.")

    tree = statements[0]

    # 2. Only allow read-only SELECT / UNION / Subquery queries (CTEs are part of Select)
    if not isinstance(tree, (exp.Select, exp.Union, exp.Subquery)):
        raise SQLSecurityError(
            f"Only SELECT queries are allowed (got {type(tree).__name__})."
        )

    # 3. Walk every node in the AST to catch nested dangerous expressions or functions
    for node in tree.walk():
        if isinstance(node, BLOCKED_EXPRESSIONS):
            raise SQLSecurityError(
                f"Blocked SQL operation detected: {type(node).__name__}"
            )
        if isinstance(node, exp.Func):
            func_name = (node.name or node.sql_name()).lower()
            if func_name in BLOCKED_FUNCTIONS:
                raise SQLSecurityError(
                    f"Blocked function '{func_name}' is not permitted."
                )

    # 4. Enforce a hard row limit so the LLM cannot dump entire tables
    safe_cap = max(1, min(max_rows, 500))
    existing_limit = tree.args.get("limit")
    if existing_limit is not None and isinstance(existing_limit.expression, exp.Literal):
        try:
            requested = int(existing_limit.expression.this)
            safe_cap = min(requested, safe_cap)
        except ValueError:
            pass

    bounded = tree.limit(safe_cap)
    return bounded.sql(dialect="duckdb")
