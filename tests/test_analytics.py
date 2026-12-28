"""Unit tests for Step 4 anomaly detection and Vega-Lite chart spec generation."""

import json
import unittest

import server


class TestAnalytics(unittest.TestCase):
    def test_zscore_anomaly_detection(self) -> None:
        raw = server.detect_anomalies(
            dataset="car_sales_xlsx_car_data",
            columns=["Price ($)"],
            method="zscore",
            threshold=3.0,
            top_k=5,
        )
        res = json.loads(raw)
        self.assertNotIn("error", res)
        self.assertEqual(res["total_rows_analyzed"], 23906)
        self.assertGreater(res["anomaly_count"], 0)
        self.assertLessEqual(len(res["top_anomalies"]), 5)
        self.assertIn("_anomaly_score", res["top_anomalies"][0])

    def test_isolation_forest_multivariate(self) -> None:
        raw = server.detect_anomalies(
            dataset="car_sales_xlsx_car_data",
            columns=["Price ($)", "Annual Income"],
            method="isolation_forest",
            top_k=5,
        )
        res = json.loads(raw)
        self.assertNotIn("error", res)
        self.assertEqual(res["method"], "isolation_forest")
        self.assertGreater(res["anomaly_count"], 0)

    def test_generate_vega_lite_bar_chart(self) -> None:
        raw = server.generate_chart_spec(
            sql='SELECT Company, COUNT(*) AS sales FROM car_sales_xlsx_car_data GROUP BY Company ORDER BY sales DESC LIMIT 10',
            chart_type="bar",
            x_field="Company",
            y_field="sales",
            title="Top 10 Car Brands by Sales",
        )
        spec = json.loads(raw)
        self.assertNotIn("error", spec)
        self.assertEqual(spec["$schema"], "https://vega.github.io/schema/vega-lite/v5.json")
        self.assertEqual(spec["mark"]["type"], "bar")
        self.assertEqual(spec["encoding"]["x"]["type"], "nominal")
        self.assertEqual(spec["encoding"]["y"]["type"], "quantitative")
        self.assertEqual(len(spec["data"]["values"]), 10)

    def test_chart_blocks_unsafe_sql(self) -> None:
        raw = server.generate_chart_spec(
            sql="DROP TABLE car_sales_xlsx_car_data",
            chart_type="bar",
            x_field="Company",
            y_field="sales",
        )
        res = json.loads(raw)
        self.assertIn("error", res)
        self.assertIn("Security check blocked", res["error"])


if __name__ == "__main__":
    unittest.main()
