"""Unit tests for Step 3 AST SQL validation and sandboxed query execution."""

import json
import unittest

import server
from sql_guard import SQLSecurityError, validate_and_limit_sql


class TestSQLGuard(unittest.TestCase):
    def test_valid_aggregation_and_limit(self) -> None:
        raw = server.query_data(
            'SELECT Company, COUNT(*) AS sales, ROUND(AVG("Price ($)"), 2) AS avg_price '
            "FROM car_sales_xlsx_car_data GROUP BY Company ORDER BY sales DESC",
            max_rows=5,
        )
        data = json.loads(raw)
        self.assertNotIn("error", data)
        self.assertEqual(data["row_count"], 5)
        self.assertEqual(len(data["rows"]), 5)

    def test_cte_allowed_and_capped(self) -> None:
        sql = (
            "WITH top_dealers AS (SELECT Dealer_Name, COUNT(*) AS n "
            "FROM car_sales_xlsx_car_data GROUP BY Dealer_Name) "
            "SELECT * FROM top_dealers ORDER BY n DESC"
        )
        safe = validate_and_limit_sql(sql, max_rows=3)
        self.assertIn("LIMIT 3", safe.upper())

    def test_blocks_drop_table(self) -> None:
        with self.assertRaises(SQLSecurityError):
            validate_and_limit_sql("DROP TABLE car_sales_xlsx_car_data")

    def test_blocks_multi_statement_injection(self) -> None:
        with self.assertRaises(SQLSecurityError):
            validate_and_limit_sql("SELECT 1; DROP TABLE car_sales_xlsx_car_data")

    def test_blocks_file_read_function(self) -> None:
        with self.assertRaises(SQLSecurityError):
            validate_and_limit_sql("SELECT * FROM read_csv_auto('secret.csv')")

    def test_blocks_copy_to_file(self) -> None:
        with self.assertRaises(SQLSecurityError):
            validate_and_limit_sql("COPY car_sales_xlsx_car_data TO 'out.csv'")


if __name__ == "__main__":
    unittest.main()
