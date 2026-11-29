import json
import os
import re
import time
from google import genai
from google.genai import types


_DEFAULT_MODEL_CHAIN = (
    "gemini-flash-latest",
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
)


def _candidate_models():
    """Return deduplicated ordered model fallback list."""
    primary = os.environ.get("GEMINI_MODEL", "gemini-flash-latest").strip()
    seen = set()
    models = []
    for name in (primary, *_DEFAULT_MODEL_CHAIN):
        if name and name not in seen:
            seen.add(name)
            models.append(name)
    return models


def _is_retryable_or_fallback_error(exc):
    msg = str(exc).upper()
    return any(
        token in msg
        for token in (
            "503",
            "504",
            "500",
            "UNAVAILABLE",
            "DEADLINE_EXCEEDED",
            "INTERNAL",
            "429",
            "RESOURCE_EXHAUSTED",
            "404",
            "NOT_FOUND",
            "HIGH DEMAND",
            "TIMEOUT",
            "TIMED OUT",
        )
    )


def _parse_json_response(raw_text):
    """Parse JSON from LLM output, stripping optional Markdown code fences."""
    cleaned = raw_text.strip()
    fence_match = re.match(r'^```(?:json)?\s*\n?(.*?)\n?```$', cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("claims"), list):
        raise ValueError("Stage 2 narration must return a JSON object with a 'claims' list.")
    return parsed


def _create_client(api_key):
    """Create a Gemini client with fast per-request timeout and single-attempt HTTP behavior."""
    http_opts_cls = getattr(types, "HttpOptions", None)
    retry_opts_cls = getattr(types, "HttpRetryOptions", None)
    if http_opts_cls and retry_opts_cls:
        return genai.Client(
            api_key=api_key,
            http_options=http_opts_cls(
                timeout=25000,
                retry_options=retry_opts_cls(attempts=1),
            ),
        )
    return genai.Client(api_key=api_key)


def generate_report(stats_json):
    """
    Stage 2 - Narration Engine
    Prompts Gemini with the Stage 1 evidence registry (`facts`) and requires
    structured evidence-backed claims without ungrounded numeric assertions.
    Fails over quickly across active Gemini models on 503/429/404 errors.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY environment variable is missing.")

    facts = stats_json.get("facts", [])
    if not facts:
        raise ValueError("No facts found in Stage 1 output for Stage 2 narration.")

    client = _create_client(api_key)

    evidence_payload = {"facts": facts}
    prompt = f"""
You are an expert data analyst. You are given a structured Evidence Registry containing pre-computed statistical facts in JSON format.
Your task is to select the most important findings and return a JSON object of structured analytical claims referencing those facts.

CRITICAL CONSTRAINTS:
1. Every claim MUST reference an exact `fact_id` from the Evidence Registry.
2. Copy `metric`, `column`, `unit`, `group`, and `reporting_period` verbatim from the cited fact (`null` if `null` in the fact).
3. Do NOT write any raw numbers, percentages, counts, or rounded values inside `interpretation`. Python will insert the verified numerical value from the evidence registry automatically.
4. Keep `interpretation` concise, factual, and strictly consistent with the cited fact's value, direction, unit, group, and reporting period.
5. Rank claims by analytical importance across sections such as "Dataset Overview", "Key Findings", "Correlations & Relationships", "Data Quality & Outliers", and "Temporal Trends".
6. Return ONLY valid JSON matching this schema:
{{
  "report_title": "Automated Statistical Analysis Report",
  "claims": [
    {{
      "fact_id": "fact_001",
      "metric": "mean",
      "column": "revenue",
      "unit": "INR",
      "group": null,
      "reporting_period": null,
      "section": "Key Findings",
      "interpretation": "Average revenue represents the central level of transaction value."
    }}
  ]
}}

EVIDENCE REGISTRY:
{json.dumps(evidence_payload, indent=2)}
"""

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.1,
    )

    last_error = None
    for model_name in _candidate_models():
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=config,
            )
            return _parse_json_response(response.text)
        except Exception as exc:
            last_error = exc
            if not _is_retryable_or_fallback_error(exc):
                raise
            time.sleep(0.3)

    raise RuntimeError(f"All Gemini models failed after fast failover. Last error: {last_error}")
