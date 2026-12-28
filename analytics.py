"""Step 4: Local anomaly detection (scipy/scikit-learn) and Vega-Lite chart specs."""

from __future__ import annotations

import json
from typing import Any, Literal

import numpy as np
from scipy import stats
from sklearn.ensemble import IsolationForest

from db import DataCatalog


def _validate_columns(catalog: DataCatalog, dataset: str, columns: list[str]) -> list[str]:
    """Ensure requested columns exist in the dataset (prevents SQL identifier injection)."""
    catalog._require_dataset(dataset)
    desc = catalog.con.execute(f'DESCRIBE "{dataset}"').fetchall()
    valid_cols = {row[0] for row in desc}
    for col in columns:
        if col not in valid_cols:
            raise ValueError(f"Column '{col}' not found in '{dataset}'. Available: {sorted(valid_cols)}")
    return [row[0] for row in desc]


def detect_anomalies(
    catalog: DataCatalog,
    dataset: str,
    columns: list[str],
    method: Literal["zscore", "isolation_forest"] = "zscore",
    threshold: float = 3.0,
    top_k: int = 10,
) -> dict[str, Any]:
    """
    Detect statistical anomalies locally without sending raw data to the LLM.
    - 'zscore': univariate/max-abs z-score across specified numeric columns (scipy).
    - 'isolation_forest': multivariate anomaly detection (scikit-learn).
    """
    if not columns:
        raise ValueError("At least one numeric column must be provided.")

    all_cols = _validate_columns(catalog, dataset, columns)
    quoted_target = ", ".join(f'"{c}"' for c in columns)
    not_null_clause = " AND ".join(f'"{c}" IS NOT NULL' for c in columns)

    # Fetch numeric matrix + all columns for context on the top-k anomalies
    cursor = catalog.con.execute(
        f'SELECT * FROM "{dataset}" WHERE {not_null_clause}'
    )
    row_col_names = [d[0] for d in cursor.description]
    raw_rows = cursor.fetchall()
    if len(raw_rows) < 10:
        raise ValueError(f"Need at least 10 non-null rows for anomaly detection (got {len(raw_rows)}).")

    col_indices = [row_col_names.index(c) for c in columns]
    try:
        matrix = np.array([[float(r[idx]) for idx in col_indices] for r in raw_rows], dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"All target columns must be numeric: {exc}") from exc

    if method == "zscore":
        z_scores = np.abs(stats.zscore(matrix, axis=0, nan_policy="omit"))
        z_scores = np.nan_to_num(z_scores, nan=0.0)
        scores = z_scores.max(axis=1)
        is_anomaly = scores > threshold
    elif method == "isolation_forest":
        # contamination='auto' lets sklearn estimate outlier fraction cleanly
        model = IsolationForest(contamination="auto", random_state=42, n_estimators=100)
        preds = model.fit_predict(matrix)  # -1 = anomaly, 1 = normal
        # Negate decision_function so higher score = more anomalous
        scores = -model.decision_function(matrix)
        is_anomaly = preds == -1
    else:
        raise ValueError(f"Unsupported method '{method}'. Use 'zscore' or 'isolation_forest'.")

    anomaly_indices = np.where(is_anomaly)[0]
    # Sort anomalous rows by highest anomaly score first
    sorted_idx = anomaly_indices[np.argsort(-scores[anomaly_indices])]
    capped_k = max(1, min(top_k, 25))
    top_indices = sorted_idx[:capped_k]

    top_rows = []
    for idx in top_indices:
        row_dict = dict(zip(row_col_names, raw_rows[idx]))
        row_dict["_anomaly_score"] = round(float(scores[idx]), 4)
        top_rows.append(row_dict)

    # Serialize dates/decimals safely
    safe_top_rows = json.loads(json.dumps(top_rows, default=str))

    return {
        "dataset": dataset,
        "method": method,
        "columns_analyzed": columns,
        "total_rows_analyzed": len(raw_rows),
        "anomaly_count": int(len(anomaly_indices)),
        "anomaly_rate_pct": round(float(len(anomaly_indices)) / len(raw_rows) * 100, 2),
        "top_anomalies": safe_top_rows,
    }


def _infer_vega_type(values: list[Any]) -> str:
    """Infer Vega-Lite field type ('quantitative', 'temporal', or 'nominal')."""
    non_null = [v for v in values if v is not None]
    if not non_null:
        return "nominal"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
        return "quantitative"
    # Simple ISO date prefix check (YYYY-MM-DD)
    sample = str(non_null[0])
    if len(sample) >= 10 and sample[4:5] == "-" and sample[7:8] == "-":
        return "temporal"
    return "nominal"


def build_vega_lite_spec(
    catalog: DataCatalog,
    sql: str,
    chart_type: Literal["bar", "line", "point", "area"],
    x_field: str,
    y_field: str,
    color_field: str | None = None,
    title: str = "DataSheet Chart",
    max_rows: int = 200,
) -> dict[str, Any]:
    """Run a validated SQL query and package the result as a Vega-Lite v5 JSON spec."""
    result = catalog.execute_safe_sql(sql, max_rows=max_rows)
    rows = result["rows"]
    cols = result["columns"]

    for required in [x_field, y_field] + ([color_field] if color_field else []):
        if required not in cols:
            raise ValueError(f"Field '{required}' not in query result columns: {cols}")

    x_type = _infer_vega_type([r.get(x_field) for r in rows])
    y_type = _infer_vega_type([r.get(y_field) for r in rows])

    encoding: dict[str, Any] = {
        "x": {"field": x_field, "type": x_type},
        "y": {"field": y_field, "type": y_type},
    }
    if x_type == "nominal":
        encoding["x"]["sort"] = "-y"

    if color_field:
        c_type = _infer_vega_type([r.get(color_field) for r in rows])
        encoding["color"] = {"field": color_field, "type": c_type}

    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "title": title,
        "width": "container",
        "height": 320,
        "data": {"values": rows},
        "mark": {"type": chart_type, "tooltip": True},
        "encoding": encoding,
    }
