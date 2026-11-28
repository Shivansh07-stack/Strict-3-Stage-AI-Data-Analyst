import importlib.util
import json
import os
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from engine.pdf_export import generate_pdf_report
from engine.stage3_validation import extract_numbers_from_text, validate_report


def _sample_registry():
    return {
        "facts": [
            {
                "fact_id": "fact_001",
                "metric": "mean",
                "column": "revenue",
                "value": 1200,
                "unit": "INR",
                "group": None,
                "reporting_period": None,
            },
            {
                "fact_id": "fact_002",
                "metric": "mean",
                "column": "returns",
                "value": 4,
                "unit": "count",
                "group": None,
                "reporting_period": None,
            },
            {
                "fact_id": "fact_003",
                "metric": "top_category_count",
                "column": "category",
                "value": 85,
                "unit": "count",
                "group": "Electronics",
                "reporting_period": None,
            },
            {
                "fact_id": "fact_004",
                "metric": "segment1_pearson_r",
                "column": "revenue vs ad_spend",
                "value": 0.82,
                "unit": "correlation_r",
                "group": "order_date",
                "reporting_period": "first_half (2025-01-01 to 2025-06-30)",
                "metadata": {"col1": "revenue", "col2": "ad_spend"},
            },
            {
                "fact_id": "fact_005",
                "metric": "normality_p_value",
                "column": "revenue",
                "value": 0.0012,
                "unit": "p_value",
                "group": None,
                "reporting_period": None,
                "metadata": {"is_normal": False},
            },
            {
                "fact_id": "fact_006",
                "metric": "skew",
                "column": "revenue",
                "value": 1.85,
                "unit": "coefficient",
                "group": None,
                "reporting_period": None,
            },
            {
                "fact_id": "fact_007",
                "metric": "missing_count",
                "column": "returns",
                "value": 12,
                "unit": "count",
                "group": None,
                "reporting_period": None,
            },
        ]
    }


class TestStage3GroundingValidator(unittest.TestCase):
    def test_valid_claim_and_python_inserts_numbers(self):
        registry = _sample_registry()
        claims = {
            "report_title": "Sales Audit",
            "claims": [
                {
                    "fact_id": "fact_002",
                    "metric": "mean",
                    "column": "returns",
                    "unit": "count",
                    "group": None,
                    "reporting_period": None,
                    "section": "Key Findings",
                    "interpretation": "The average return count is relatively low.",
                }
            ],
        }
        result = validate_report(claims, registry)
        self.assertTrue(result["is_valid"])
        self.assertEqual(result["flags"], [])
        self.assertEqual(len(result["verified_claims"]), 1)
        self.assertIn("**4 count**", result["validated_text"])
        self.assertIn("[fact_002]", result["validated_text"])

    def test_rejects_context_swap_1200_for_returns(self):
        registry = _sample_registry()
        # Case A: Cites fact_002 (returns=4) but writes 1,200 from revenue
        res_wrong_num = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_002",
                        "metric": "mean",
                        "column": "returns",
                        "unit": "count",
                        "interpretation": "The average number of returns was 1,200.",
                    }
                ]
            },
            registry,
        )
        self.assertFalse(res_wrong_num["is_valid"])
        self.assertEqual(len(res_wrong_num["flags"]), 1)

        # Case B: Cites fact_001 (revenue=1200) but attributes it to returns in text
        res_wrong_col_text = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_001",
                        "metric": "mean",
                        "column": "revenue",
                        "unit": "INR",
                        "interpretation": "The average number of returns was 1,200 INR.",
                    }
                ]
            },
            registry,
        )
        self.assertFalse(res_wrong_col_text["is_valid"])
        self.assertTrue(
            any("Column mismatch" in r for r in res_wrong_col_text["flags"][0]["reasons"])
        )

    def test_no_zero_to_ten_exemption(self):
        registry = _sample_registry()
        # 7 is in 0-10, but fact_002's value is 4 -> must be rejected!
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_002",
                        "metric": "mean",
                        "column": "returns",
                        "unit": "count",
                        "interpretation": "The average return count is 7.",
                    }
                ]
            },
            registry,
        )
        self.assertFalse(result["is_valid"])
        self.assertTrue(
            any("Unverified or mismatched number '7'" in r for r in result["flags"][0]["reasons"])
        )
        self.assertEqual(len(extract_numbers_from_text("Values 0, 5, and 10")), 3)

    def test_unknown_fact_id_rejected(self):
        result = validate_report(
            {"claims": [{"fact_id": "fact_999", "interpretation": "Made up claim."}]},
            _sample_registry(),
        )
        self.assertFalse(result["is_valid"])
        self.assertIn("Unknown or missing fact_id", result["flags"][0]["reasons"][0])

    def test_metric_and_column_mismatch_rejected(self):
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_001",
                        "metric": "median",
                        "column": "returns",
                        "unit": "INR",
                        "interpretation": "Revenue shows steady performance.",
                    }
                ]
            },
            _sample_registry(),
        )
        self.assertFalse(result["is_valid"])
        reasons = " ".join(result["flags"][0]["reasons"])
        self.assertIn("Metric mismatch", reasons)
        self.assertIn("Column mismatch", reasons)

    def test_group_validation_when_applicable(self):
        registry = _sample_registry()
        bad_missing_group = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_003",
                        "metric": "top_category_count",
                        "column": "category",
                        "unit": "count",
                        "group": None,
                        "interpretation": "Category count is high.",
                    }
                ]
            },
            registry,
        )
        self.assertFalse(bad_missing_group["is_valid"])

        good_group = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_003",
                        "metric": "top_category_count",
                        "column": "category",
                        "unit": "count",
                        "group": "Electronics",
                        "interpretation": "Electronics is the top category.",
                    }
                ]
            },
            registry,
        )
        self.assertTrue(good_group["is_valid"])
        self.assertIn("group: *Electronics*", good_group["validated_text"])

    def test_reporting_period_validation_when_applicable(self):
        registry = _sample_registry()
        bad_period = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_004",
                        "metric": "segment1_pearson_r",
                        "column": "revenue vs ad_spend",
                        "unit": "correlation_r",
                        "group": "order_date",
                        "reporting_period": "second_half",
                        "interpretation": "Revenue and ad_spend show positive correlation.",
                    }
                ]
            },
            registry,
        )
        self.assertFalse(bad_period["is_valid"])

        good_period = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_004",
                        "metric": "segment1_pearson_r",
                        "column": "revenue vs ad_spend",
                        "unit": "correlation_r",
                        "group": "order_date",
                        "reporting_period": "first_half (2025-01-01 to 2025-06-30)",
                        "interpretation": "Revenue and ad_spend show strong positive correlation.",
                    }
                ]
            },
            registry,
        )
        self.assertTrue(good_period["is_valid"])

    def test_unit_mismatch_rejected(self):
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_001",
                        "metric": "mean",
                        "column": "revenue",
                        "unit": "USD",
                        "interpretation": "Average revenue in USD is high.",
                    }
                ]
            },
            _sample_registry(),
        )
        self.assertFalse(result["is_valid"])
        self.assertTrue(any("Unit mismatch" in r for r in result["flags"][0]["reasons"]))

    def test_interpretation_contradictions_rejected(self):
        registry = _sample_registry()
        contradictory_claims = {
            "claims": [
                {
                    "fact_id": "fact_004",
                    "metric": "segment1_pearson_r",
                    "column": "revenue vs ad_spend",
                    "unit": "correlation_r",
                    "group": "order_date",
                    "reporting_period": "first_half (2025-01-01 to 2025-06-30)",
                    "interpretation": "Revenue and ad_spend have a negative correlation.",
                },
                {
                    "fact_id": "fact_005",
                    "metric": "normality_p_value",
                    "column": "revenue",
                    "unit": "p_value",
                    "interpretation": "Revenue is normally distributed.",
                },
                {
                    "fact_id": "fact_006",
                    "metric": "skew",
                    "column": "revenue",
                    "unit": "coefficient",
                    "interpretation": "Revenue distribution is left-skewed.",
                },
                {
                    "fact_id": "fact_007",
                    "metric": "missing_count",
                    "column": "returns",
                    "unit": "count",
                    "interpretation": "Returns has no missing values.",
                },
            ]
        }
        result = validate_report(contradictory_claims, registry)
        self.assertFalse(result["is_valid"])
        self.assertEqual(len(result["flags"]), 4)
        self.assertEqual(len(result["verified_claims"]), 0)

    def test_unstructured_text_rejected(self):
        result = validate_report("The average returns was 1200.", _sample_registry())
        self.assertFalse(result["is_valid"])
        self.assertIn("<mark class='unverified'", result["validated_text"])


class TestStage2NarrationMocked(unittest.TestCase):
    def test_generate_report_parses_structured_claims(self):
        # Provide lightweight google.genai stub if google-genai isn't installed in test Python
        fake_google = types.ModuleType("google")
        fake_genai = types.ModuleType("google.genai")
        fake_types = types.ModuleType("google.genai.types")

        class FakeConfig:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        fake_types.GenerateContentConfig = FakeConfig
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = types.SimpleNamespace(
            text=json.dumps({
                "report_title": "Mocked Report",
                "claims": [
                    {
                        "fact_id": "fact_002",
                        "metric": "mean",
                        "column": "returns",
                        "unit": "count",
                        "group": None,
                        "reporting_period": None,
                        "section": "Key Findings",
                        "interpretation": "The average return count is relatively low.",
                    }
                ],
            })
        )
        fake_genai.Client = MagicMock(return_value=mock_client)
        fake_genai.types = fake_types
        fake_google.genai = fake_genai

        with patch.dict(
            sys.modules,
            {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_types},
        ), patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            sys.modules.pop("engine.stage2_narration", None)
            import engine.stage2_narration as stage2
            out = stage2.generate_report(_sample_registry())

        self.assertEqual(out["report_title"], "Mocked Report")
        self.assertEqual(len(out["claims"]), 1)
        result = validate_report(out, _sample_registry())
        self.assertTrue(result["is_valid"])
        self.assertIn("**4 count**", result["validated_text"])


@unittest.skipUnless(
    importlib.util.find_spec("pandas") is not None
    and importlib.util.find_spec("scipy") is not None
    and importlib.util.find_spec("sklearn") is not None
    and importlib.util.find_spec("statsmodels") is not None,
    "pandas/scipy/sklearn/statsmodels not installed in current Python",
)
class TestStage1EvidenceRegistry(unittest.TestCase):
    def test_process_dataframe_builds_facts_registry(self):
        import pandas as pd
        from engine.stage1_stats import process_dataframe

        df = pd.DataFrame({
            "revenue_inr": [1000, 1200, 1400, 1100, 1300],
            "returns": [2, 4, 5, 4, 5],
            "category": ["Electronics", "Electronics", "Books", "Electronics", "Books"],
        })
        stats_json = process_dataframe(df)
        self.assertIn("facts", stats_json)
        facts = stats_json["facts"]
        self.assertTrue(any(f["metric"] == "mean" and f["column"] == "revenue_inr" and f["unit"] == "INR" for f in facts))
        self.assertTrue(any(f["metric"] == "mean" and f["column"] == "returns" and f["unit"] == "count" for f in facts))
        self.assertTrue(any(f["metric"] == "top_category_count" and f["group"] == "Electronics" for f in facts))
        self.assertIn("dashboard", stats_json)
        self.assertEqual(stats_json["dashboard"]["kpis"]["rows"], 5)
        self.assertIn("revenue_inr", stats_json["dashboard"]["distributions"])
        self.assertGreater(len(stats_json["dashboard"]["correlation_matrix"]), 0)
        self.assertEqual(len(stats_json["dashboard"]["scatter_sample"]), 5)


class TestPDFExport(unittest.TestCase):
    def test_generate_pdf_report_returns_valid_pdf_bytes(self):
        registry = _sample_registry()
        validated = validate_report(
            {
                "report_title": "Sales PDF Test",
                "claims": [
                    {
                        "fact_id": "fact_001",
                        "metric": "mean",
                        "column": "revenue",
                        "unit": "INR",
                        "section": "Key Findings",
                        "interpretation": "Average revenue is strong.",
                    },
                    {
                        "fact_id": "fact_002",
                        "metric": "mean",
                        "column": "returns",
                        "unit": "count",
                        "section": "Key Findings",
                        "interpretation": "The average return count is relatively low.",
                    },
                ],
            },
            registry,
        )
        pdf_bytes = generate_pdf_report({
            "dataset_name": "sales_2025.csv",
            "stats": registry,
            "verified_claims": validated["verified_claims"],
            "flags": validated["flags"],
            "is_valid": validated["is_valid"],
            "report_validated": validated["validated_text"],
        })
        self.assertIsInstance(pdf_bytes, bytes)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1."))
        self.assertIn(b"%%EOF", pdf_bytes)
        self.assertIn(b"sales_2025.csv", pdf_bytes)
        self.assertIn(b"1,200 INR", pdf_bytes)

    def test_generate_pdf_report_handles_multipage_and_flags(self):
        registry = _sample_registry()
        many_claims = [
            {
                "fact_id": "fact_002",
                "metric": "mean",
                "column": "returns",
                "unit": "count",
                "section": f"Section {i // 10}",
                "interpretation": f"Repeated grounded observation number text block for entry verification.",
            }
            for i in range(45)
        ]
        many_claims.append({
            "fact_id": "fact_999",
            "interpretation": "Hallucinated claim",
        })
        validated = validate_report({"claims": many_claims}, registry)
        pdf_bytes = generate_pdf_report({
            "dataset_name": "multi.csv",
            "stats": registry,
            "verified_claims": validated["verified_claims"],
            "flags": validated["flags"],
            "is_valid": validated["is_valid"],
            "report_validated": validated["validated_text"],
        })
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1."))
        self.assertIn(b"%%EOF", pdf_bytes)
        self.assertIn(b"fact_999", pdf_bytes)


if __name__ == "__main__":
    unittest.main()
