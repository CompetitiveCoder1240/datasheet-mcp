"""Step 2: DataSheet MCP Server exposing local datasets as MCP Resources."""

import json

from mcp.server.mcpserver import MCPServer

from db import DataCatalog
from sql_guard import SQLSecurityError

mcp = MCPServer("datasheet-analyst")
catalog = DataCatalog()


@mcp.tool()
def ping_analyst(message: str = "hello") -> str:
    """Verify the DataSheet MCP server is alive and responding."""
    return f"DataSheet Analyst MCP is online! Loaded datasets: {len(catalog.datasets)}. Message: {message}"


@mcp.tool()
def query_data(sql: str, max_rows: int = 50) -> str:
    """
    Execute a read-only DuckDB SQL SELECT query against loaded datasets.
    Queries are AST-validated (no DROP/INSERT/COPY/file reads) and row-limited.
    Check data://datasets and data://{dataset}/schema before writing SQL.
    """
    try:
        result = catalog.execute_safe_sql(sql, max_rows=max_rows)
        return json.dumps(result, indent=2)
    except SQLSecurityError as exc:
        return json.dumps({"error": f"Security check blocked query: {exc}"})
    except Exception as exc:
        return json.dumps({"error": f"Query execution failed: {exc}"})


@mcp.resource("data://datasets")
def list_datasets() -> str:
    """List all local datasets loaded into the sandboxed DuckDB catalog."""
    return json.dumps(catalog.list_datasets(), indent=2)


@mcp.resource("data://{dataset}/schema")
def get_dataset_schema(dataset: str) -> str:
    """Return schema, column types, null percentages, and summary stats for a dataset."""
    return json.dumps(catalog.get_schema_and_stats(dataset), indent=2, default=str)


@mcp.resource("data://{dataset}/sample")
def get_dataset_sample(dataset: str) -> str:
    """Return 5 sample rows from a dataset without exposing the full file."""
    return json.dumps(catalog.get_sample_rows(dataset, limit=5), indent=2)


if __name__ == "__main__":
    mcp.run(transport="stdio")
