"""Step 2: Local dataset discovery, DuckDB loading, and metadata inspection."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import duckdb

from sql_guard import validate_and_limit_sql

DATA_DIR = Path(__file__).parent / "data"


def _sanitize_name(raw: str) -> str:
    """Convert an arbitrary filename into a clean SQL-safe identifier."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"ds_{cleaned}"
    return cleaned


class DataCatalog:
    """Loads local CSV/Parquet/SQLite files into a sandboxed DuckDB instance."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.data_dir = data_dir
        self.con = duckdb.connect(":memory:")
        self.datasets: dict[str, dict[str, Any]] = {}
        self._load_all()
        # Lock down DuckDB after loading so queries cannot read/write arbitrary files.
        self.con.execute("SET enable_external_access=false")

    def _register_table(self, name: str, source_file: str, file_type: str) -> None:
        row_count = self.con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        cols = self.con.execute(f'DESCRIBE "{name}"').fetchall()
        self.datasets[name] = {
            "name": name,
            "source_file": source_file,
            "type": file_type,
            "row_count": row_count,
            "column_count": len(cols),
        }

    def _load_all(self) -> None:
        if not self.data_dir.exists():
            return

        for path in sorted(self.data_dir.iterdir()):
            if not path.is_file():
                continue

            suffix = path.suffix.lower()
            base_name = _sanitize_name(path.stem)
            file_str = str(path.resolve())

            if suffix == ".csv":
                self.con.execute(
                    f'CREATE TABLE "{base_name}" AS SELECT * FROM read_csv_auto(?)',
                    [file_str],
                )
                self._register_table(base_name, path.name, "csv")

            elif suffix == ".parquet":
                self.con.execute(
                    f'CREATE TABLE "{base_name}" AS SELECT * FROM read_parquet(?)',
                    [file_str],
                )
                self._register_table(base_name, path.name, "parquet")

            elif suffix in {".sqlite", ".db"}:
                alias = f"ext_{base_name}"
                self.con.execute(
                    f'ATTACH ? AS "{alias}" (TYPE sqlite, READ_ONLY)',
                    [file_str],
                )
                tables = self.con.execute(
                    "SELECT table_name FROM information_schema.tables "
                    f"WHERE table_catalog = ?",
                    [alias],
                ).fetchall()
                for (tbl,) in tables:
                    ds_name = _sanitize_name(f"{base_name}_{tbl}")
                    self.con.execute(
                        f'CREATE TABLE "{ds_name}" AS SELECT * FROM "{alias}"."{tbl}"'
                    )
                    self._register_table(ds_name, f"{path.name}:{tbl}", "sqlite")
                self.con.execute(f'DETACH "{alias}"')

    def _require_dataset(self, dataset: str) -> str:
        if dataset not in self.datasets:
            available = ", ".join(self.datasets.keys()) or "(none)"
            raise ValueError(f"Unknown dataset '{dataset}'. Available: {available}")
        return dataset

    def list_datasets(self) -> list[dict[str, Any]]:
        """Return metadata for all loaded datasets."""
        return list(self.datasets.values())

    def get_schema_and_stats(self, dataset: str) -> dict[str, Any]:
        """Return column types, null %, min/max, and unique counts via DuckDB SUMMARIZE."""
        name = self._require_dataset(dataset)
        cursor = self.con.execute(f'SUMMARIZE "{name}"')
        col_names = [desc[0] for desc in cursor.description]
        summary_rows = [
            dict(zip(col_names, row)) for row in cursor.fetchall()
        ]
        return {
            "dataset": self.datasets[name],
            "columns": summary_rows,
        }

    def get_sample_rows(self, dataset: str, limit: int = 5) -> dict[str, Any]:
        """Return a small sample of rows (capped at 20) as JSON-safe dicts."""
        name = self._require_dataset(dataset)
        safe_limit = max(1, min(limit, 20))
        cursor = self.con.execute(f'SELECT * FROM "{name}" LIMIT ?', [safe_limit])
        col_names = [desc[0] for desc in cursor.description]
        # default=str handles DATE/TIMESTAMP/Decimal cleanly during JSON serialization
        rows = json.loads(
            json.dumps([dict(zip(col_names, r)) for r in cursor.fetchall()], default=str)
        )
        return {
            "dataset": name,
            "sample_size": len(rows),
            "rows": rows,
        }

    def execute_safe_sql(self, sql: str, max_rows: int = 100) -> dict[str, Any]:
        """Validate SQL via AST, enforce row limits, and run on sandboxed DuckDB."""
        safe_sql = validate_and_limit_sql(sql, max_rows=max_rows)
        cursor = self.con.execute(safe_sql)
        col_names = [desc[0] for desc in cursor.description]
        rows = json.loads(
            json.dumps([dict(zip(col_names, r)) for r in cursor.fetchall()], default=str)
        )
        return {
            "validated_sql": safe_sql,
            "row_count": len(rows),
            "columns": col_names,
            "rows": rows,
        }
