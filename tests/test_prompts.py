"""Unit tests for Step 5 MCP prompts registration."""

import asyncio
import unittest

import server


class TestPrompts(unittest.TestCase):
    def test_prompts_registered(self) -> None:
        prompts = asyncio.run(server.mcp.list_prompts())
        names = {p.name for p in prompts}
        self.assertIn("data_quality_audit", names)
        self.assertIn("cohort_analysis", names)

    def test_prompt_rendering(self) -> None:
        audit_text = server.data_quality_audit("car_sales_xlsx_car_data")
        self.assertIn("data://car_sales_xlsx_car_data/schema", audit_text)
        cohort_text = server.cohort_analysis("car_sales_xlsx_car_data")
        self.assertIn("generate_chart_spec", cohort_text)


if __name__ == "__main__":
    unittest.main()
