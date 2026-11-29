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

from engine.pdf_export import _collect_report_lines, _generate_fallback_pdf, generate_pdf_report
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
            {
                "claims": [
                    {
                        "fact_id": "fact_999",
                        "metric": "mean",
                        "column": "revenue",
                        "unit": "INR",
                        "interpretation": "Made up claim.",
                    }
                ]
            },
            _sample_registry(),
        )
        self.assertFalse(result["is_valid"])
        self.assertTrue(any("Unknown or missing fact_id" in r for r in result["flags"][0]["reasons"]))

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


class TestValidatorScenariosAndCombinations(unittest.TestCase):
    """Explicit single-fault and multi-fault validator verification scenarios."""

    def setUp(self):
        self.registry = _sample_registry()
        self.registry["facts"].extend([
            {
                "fact_id": "fact_008",
                "metric": "pearson_r",
                "column": "revenue vs ad_spend",
                "value": 0.35,
                "unit": "correlation_r",
                "group": None,
                "reporting_period": None,
                "metadata": {"col1": "revenue", "col2": "ad_spend"},
            },
            {
                "fact_id": "fact_009",
                "metric": "pearson_p_corrected",
                "column": "revenue vs ad_spend",
                "value": 0.14,
                "unit": "p_value",
                "group": None,
                "reporting_period": None,
                "metadata": {"col1": "revenue", "col2": "ad_spend"},
            },
            {
                "fact_id": "fact_010",
                "metric": "segment2_pearson_r",
                "column": "revenue vs ad_spend",
                "value": 0.41,
                "unit": "correlation_r",
                "group": "order_date",
                "reporting_period": "second_half (2025-07-01 to 2025-12-31)",
                "metadata": {"col1": "revenue", "col2": "ad_spend"},
            },
        ])

    def test_01_correct_fact_correct_interpretation_passes(self):
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_001",
                        "metric": "mean",
                        "column": "revenue",
                        "unit": "INR",
                        "group": None,
                        "reporting_period": None,
                        "interpretation": "Average revenue reflects typical order value.",
                    }
                ]
            },
            self.registry,
        )
        self.assertTrue(result["is_valid"])
        self.assertEqual(result["flags"], [])
        self.assertIn("**1,200 INR**", result["validated_text"])

    def test_02_correct_fact_id_wrong_metric_rejected(self):
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_001",
                        "metric": "median",
                        "column": "revenue",
                        "unit": "INR",
                        "interpretation": "The median revenue value is reported.",
                    }
                ]
            },
            self.registry,
        )
        self.assertFalse(result["is_valid"])
        self.assertTrue(any("Metric mismatch" in r for r in result["flags"][0]["reasons"]))

    def test_03_correct_metric_wrong_column_rejected(self):
        # Even if structured column says 'revenue', mentioning 'returns' in interpretation must fail,
        # and structured column='returns' on fact_001 must fail.
        for bad_claim in (
            {
                "fact_id": "fact_001",
                "metric": "mean",
                "column": "returns",
                "unit": "INR",
                "interpretation": "Average returns are high.",
            },
            {
                "fact_id": "fact_001",
                "metric": "mean",
                "column": "revenue",
                "unit": "INR",
                "interpretation": "Average revenue is much higher than returns.",
            },
        ):
            result = validate_report({"claims": [bad_claim]}, self.registry)
            self.assertFalse(result["is_valid"])
            self.assertTrue(any("Column mismatch" in r for r in result["flags"][0]["reasons"]))

    def test_04_correct_correlation_reversed_direction_rejected(self):
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_008",
                        "metric": "pearson_r",
                        "column": "revenue vs ad_spend",
                        "unit": "correlation_r",
                        "interpretation": "Revenue and ad_spend are negatively correlated.",
                    }
                ]
            },
            self.registry,
        )
        self.assertFalse(result["is_valid"])
        self.assertTrue(
            any("negative correlation" in r.lower() for r in result["flags"][0]["reasons"])
        )

    def test_05_correct_value_wrong_unit_rejected(self):
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_001",
                        "metric": "mean",
                        "column": "revenue",
                        "unit": "USD",
                        "interpretation": "Average revenue was 1,200 USD.",
                    }
                ]
            },
            self.registry,
        )
        self.assertFalse(result["is_valid"])
        self.assertTrue(any("Unit mismatch" in r for r in result["flags"][0]["reasons"]))

    def test_06_correct_value_wrong_reporting_period_rejected(self):
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_004",
                        "metric": "segment1_pearson_r",
                        "column": "revenue vs ad_spend",
                        "unit": "correlation_r",
                        "group": "order_date",
                        "reporting_period": "second_half (2025-07-01 to 2025-12-31)",
                        "interpretation": "Revenue and ad_spend correlate strongly in the second half.",
                    }
                ]
            },
            self.registry,
        )
        self.assertFalse(result["is_valid"])
        self.assertTrue(
            any("Reporting period" in r for r in result["flags"][0]["reasons"])
        )

    def test_07_unsupported_number_in_interpretation_rejected(self):
        for bad_num_text in (
            "Average return count is 9.",
            "Average return count is 0.",
            "Average return count is 1e2.",
            "Average return count is 1200.",
        ):
            result = validate_report(
                {
                    "claims": [
                        {
                            "fact_id": "fact_002",
                            "metric": "mean",
                            "column": "returns",
                            "unit": "count",
                            "interpretation": bad_num_text,
                        }
                    ]
                },
                self.registry,
            )
            self.assertFalse(result["is_valid"], msg=f"Should reject: {bad_num_text}")
            self.assertTrue(
                any("Unverified or mismatched number" in r for r in result["flags"][0]["reasons"])
            )

    def test_08_unsupported_qualitative_claims_rejected(self):
        unsupported_cases = [
            # Causal claim on correlation
            {
                "fact_id": "fact_008",
                "metric": "pearson_r",
                "column": "revenue vs ad_spend",
                "unit": "correlation_r",
                "interpretation": "Ad_spend directly causes higher revenue.",
            },
            # Overstated strength (r=0.35 claimed as strong)
            {
                "fact_id": "fact_008",
                "metric": "pearson_r",
                "column": "revenue vs ad_spend",
                "unit": "correlation_r",
                "interpretation": "Revenue and ad_spend show a very strong correlation.",
            },
            # Claiming significance when p=0.14 >= 0.05
            {
                "fact_id": "fact_009",
                "metric": "pearson_p_corrected",
                "column": "revenue vs ad_spend",
                "unit": "p_value",
                "interpretation": "The relationship between revenue and ad_spend is statistically significant.",
            },
            # Temporal trend on static non-periodic fact
            {
                "fact_id": "fact_001",
                "metric": "mean",
                "column": "revenue",
                "unit": "INR",
                "interpretation": "Revenue shows an upward trend over time.",
            },
        ]
        for claim in unsupported_cases:
            result = validate_report({"claims": [claim]}, self.registry)
            self.assertFalse(result["is_valid"], msg=f"Should reject qualitative claim: {claim}")
            self.assertEqual(len(result["verified_claims"]), 0)

    def test_09_missing_or_malformed_claim_fields_rejected(self):
        malformed_claims = [
            # Missing required 'metric', 'column', 'unit'
            {"fact_id": "fact_001", "interpretation": "Revenue is high."},
            # None / empty field values
            {"fact_id": "fact_001", "metric": None, "column": "revenue", "unit": "", "interpretation": "Revenue is high."},
            # Unhashable / wrong types (must not crash!)
            {"fact_id": ["fact_001"], "metric": 123, "column": {}, "unit": "INR", "interpretation": ["bad"]},
            # Non-dict claim item
            "raw string claim",
        ]
        for bad_claim in malformed_claims:
            result = validate_report({"claims": [bad_claim]}, self.registry)
            self.assertFalse(result["is_valid"], msg=f"Should reject malformed claim: {bad_claim}")
            self.assertEqual(len(result["verified_claims"]), 0)
            self.assertGreater(len(result["flags"]), 0)

        # Malformed stats_json registry
        bad_reg_result = validate_report({"claims": []}, {"facts": None})
        self.assertFalse(bad_reg_result["is_valid"])

    def test_10_combined_errors_all_detected_together(self):
        # Combination A: wrong metric + wrong column + wrong unit + unsupported number (7) + causal claim
        combo_a = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_001",
                        "metric": "median",
                        "column": "returns",
                        "unit": "USD",
                        "interpretation": "Median returns of 7 USD directly causes higher sales.",
                    }
                ]
            },
            self.registry,
        )
        self.assertFalse(combo_a["is_valid"])
        reasons_a = " | ".join(combo_a["flags"][0]["reasons"])
        self.assertIn("Metric mismatch", reasons_a)
        self.assertIn("Column mismatch", reasons_a)
        self.assertIn("Unit mismatch", reasons_a)
        self.assertIn("Unverified or mismatched number '7'", reasons_a)
        self.assertIn("Unsupported causal claim", reasons_a)

        # Combination B: wrong group + wrong reporting period + reversed correlation + unsupported number (0.99)
        combo_b = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_004",
                        "metric": "segment1_pearson_r",
                        "column": "revenue vs ad_spend",
                        "unit": "correlation_r",
                        "group": "wrong_date_col",
                        "reporting_period": "second_half (2025-07-01 to 2025-12-31)",
                        "interpretation": "Revenue and ad_spend are negatively correlated at 0.99 in the second half.",
                    }
                ]
            },
            self.registry,
        )
        self.assertFalse(combo_b["is_valid"])
        reasons_b = " | ".join(combo_b["flags"][0]["reasons"])
        self.assertIn("Group mismatch", reasons_b)
        self.assertIn("Reporting period", reasons_b)
        self.assertIn("negative correlation", reasons_b.lower())
        self.assertIn("Unverified or mismatched number '0.99'", reasons_b)

        # Combination C: missing fields + temporal claim + unsupported small integer (3)
        combo_c = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_002",
                        "metric": "mean",
                        "column": None,
                        "interpretation": "Returns grew by 3 over time.",
                    }
                ]
            },
            self.registry,
        )
        self.assertFalse(combo_c["is_valid"])
        reasons_c = " | ".join(combo_c["flags"][0]["reasons"])
        self.assertIn("Malformed claim field 'column'", reasons_c)
        self.assertIn("Missing required claim field 'unit'", reasons_c)
        self.assertIn("Unsupported temporal/trend claim", reasons_c)
        self.assertIn("Unverified or mismatched number '3'", reasons_c)

    def test_11_mixed_valid_and_invalid_claims_isolates_failures(self):
        result = validate_report(
            {
                "claims": [
                    {
                        "fact_id": "fact_002",
                        "metric": "mean",
                        "column": "returns",
                        "unit": "count",
                        "interpretation": "The average return count is relatively low.",
                    },
                    {
                        "fact_id": "fact_001",
                        "metric": "median",
                        "column": "revenue",
                        "unit": "USD",
                        "interpretation": "Median revenue was 500 USD.",
                    },
                ]
            },
            self.registry,
        )
        self.assertFalse(result["is_valid"])
        self.assertEqual(len(result["verified_claims"]), 1)
        self.assertEqual(result["verified_claims"][0]["fact_id"], "fact_002")
        self.assertEqual(len(result["flags"]), 1)
        self.assertEqual(result["flags"][0]["fact_id"], "fact_001")
        self.assertIn("**4 count**", result["validated_text"])
        self.assertIn("Rejected / Unverified Claims", result["validated_text"])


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

    def test_generate_report_falls_back_on_503_and_404(self):
        fake_google = types.ModuleType("google")
        fake_genai = types.ModuleType("google.genai")
        fake_types = types.ModuleType("google.genai.types")

        class FakeConfig:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        fake_types.GenerateContentConfig = FakeConfig
        calls = []

        def fake_generate_content(model, contents, config):
            calls.append(model)
            if len(calls) <= 2:
                raise RuntimeError("503 UNAVAILABLE. high demand")
            if len(calls) == 3:
                raise RuntimeError("404 NOT_FOUND")
            return types.SimpleNamespace(
                text=json.dumps({
                    "report_title": "Fallback Report",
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

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = fake_generate_content
        fake_genai.Client = MagicMock(return_value=mock_client)
        fake_genai.types = fake_types
        fake_google.genai = fake_genai

        with patch.dict(
            sys.modules,
            {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_types},
        ), patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch("time.sleep"):
            sys.modules.pop("engine.stage2_narration", None)
            import engine.stage2_narration as stage2
            out = stage2.generate_report(_sample_registry())

        self.assertEqual(out["report_title"], "Fallback Report")
        self.assertGreaterEqual(len(calls), 3)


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
        payload = {
            "dataset_name": "sales_2025.csv",
            "stats": registry,
            "verified_claims": validated["verified_claims"],
            "flags": validated["flags"],
            "is_valid": validated["is_valid"],
            "report_validated": validated["validated_text"],
        }
        pdf_bytes = generate_pdf_report(payload)
        self.assertIsInstance(pdf_bytes, bytes)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1."))
        self.assertIn(b"%%EOF", pdf_bytes)
        self.assertGreater(len(pdf_bytes), 500)

        fallback_bytes = _generate_fallback_pdf(_collect_report_lines(payload))
        self.assertIn(b"sales_2025.csv", fallback_bytes)
        self.assertIn(b"1,200 INR", fallback_bytes)

    def test_generate_pdf_report_handles_multipage_and_flags(self):
        registry = _sample_registry()
        many_claims = [
            {
                "fact_id": "fact_002",
                "metric": "mean",
                "column": "returns",
                "unit": "count",
                "section": f"Section {i // 10}",
                "interpretation": "Repeated grounded observation text block for entry verification.",
            }
            for i in range(45)
        ]
        many_claims.append({
            "fact_id": "fact_999",
            "metric": "mean",
            "column": "returns",
            "unit": "count",
            "interpretation": "Hallucinated claim",
        })
        validated = validate_report({"claims": many_claims}, registry)
        payload = {
            "dataset_name": "multi.csv",
            "stats": registry,
            "verified_claims": validated["verified_claims"],
            "flags": validated["flags"],
            "is_valid": validated["is_valid"],
            "report_validated": validated["validated_text"],
        }
        pdf_bytes = generate_pdf_report(payload)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1."))
        self.assertIn(b"%%EOF", pdf_bytes)
        fallback_bytes = _generate_fallback_pdf(_collect_report_lines(payload))
        self.assertIn(b"fact_999", fallback_bytes)


if __name__ == "__main__":
    unittest.main()
