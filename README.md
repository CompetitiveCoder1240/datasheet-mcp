# DataSheet / CSV-to-Insight MCP Server

A local-first **Model Context Protocol (MCP)** server built with Python (`mcp` v2 `MCPServer`), **DuckDB**, **`sqlglot`**, **`scipy`**, and **`scikit-learn`** to safely analyze local CSV, Parquet, and SQLite files without uploading raw datasets to an LLM.

## Features
* **MCP Resources** (`db.py`, `server.py`):
  * `data://datasets` — Lists all loaded datasets, file types, and row/column counts.
  * `data://{dataset}/schema` — Column types, null percentages, min/max, and unique counts via DuckDB `SUMMARIZE`.
  * `data://{dataset}/sample` — Capped 5-row sample.
* **MCP Tools** (`server.py`, `analytics.py`):
  * `query_data` — Runs read-only SQL queries protected by `sqlglot` AST validation + row limits.
  * `detect_anomalies` — Local outlier detection using `scipy` Z-score or `scikit-learn` Isolation Forest.
  * `generate_chart_spec` — Executes AST-validated SQL and emits **Vega-Lite v5 JSON** chart specs.
* **MCP Prompts** (`server.py`):
  * `data_quality_audit` — Guided data-health & anomaly audit workflow.
  * `cohort_analysis` — Guided CTE cohort-retention/spend + chart workflow.

## Security Model
1. **Load-Then-Lock DuckDB (`db.py`)**: Datasets in `data/` are loaded into `:memory:` tables at startup, then `SET enable_external_access=false` disables all filesystem and network access.
2. **AST SQL Firewall (`sql_guard.py`)**: `sqlglot` parses every query into an AST, allows only single `SELECT`/`UNION`/`Subquery` statements, walks every node to block DDL/DML and file-reading functions (`read_csv_auto`, `read_parquet`, `glob`, etc.), and enforces a hard `LIMIT`.

## Connect to Claude Desktop or Cursor
Add this to your `claude_desktop_config.json` (or `.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "datasheet-analyst": {
      "command": "C:\\Users\\HEMISH Y\\Desktop\\datasheet-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\Users\\HEMISH Y\\Desktop\\datasheet-mcp\\server.py"]
    }
  }
}
```

## Run Unit Tests
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
