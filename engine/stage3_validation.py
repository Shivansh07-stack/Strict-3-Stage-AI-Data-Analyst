import html
import json
import re


_METRIC_EXCLUSIVE_KEYWORDS = {
    "mean": (r"\bmean\b", r"\baverage\b"),
    "median": (r"\bmedian\b",),
    "std": (r"\bstandard deviation\b", r"\bstd(?:\s+dev)?\b"),
    "iqr": (r"\binterquartile range\b", r"\biqr\b"),
    "skew": (r"\bskew(?:ness)?\b",),
    "kurtosis": (r"\bkurtosis\b",),
    "normality_p_value": (r"\bnormality\b", r"\bnormal distribution\b", r"\bshapiro\b"),
    "pearson_r": (r"\bpearson\b", r"\bcorrelation\b"),
    "spearman_r": (r"\bspearman\b", r"\bcorrelation\b"),
    "missing_count": (r"\bmissing\b",),
    "missing_percent": (r"\bmissing\b",),
    "outlier_count": (r"\boutliers?\b",),
    "outlier_percent": (r"\boutliers?\b",),
    "multivariate_outlier_count": (r"\bmultivariate outliers?\b", r"\boutliers?\b"),
    "multivariate_outlier_percent": (r"\bmultivariate outliers?\b", r"\boutliers?\b"),
}

_CURRENCY_UNIT_PATTERNS = {
    "INR": (r"\binr\b", r"\brupees?\b", r"₹"),
    "USD": (r"\busd\b", r"\bdollars?\b", r"\$"),
    "EUR": (r"\beur\b", r"\beuros?\b", r"€"),
    "GBP": (r"\bgbp\b", r"\bpounds?\b", r"£"),
}


def extract_numbers_from_text(text):
    """
    Extract all numeric literals from text (including 0-10; no small-integer exemption).
    Matches integers, decimals, comma-formatted numbers, leading-dot decimals, and
    scientific notation.
    """
    pattern = r'-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?|-?\.\d+(?:[eE][-+]?\d+)?'
    numbers = []
    for match in re.finditer(pattern, text):
        raw_str = match.group(0)
        clean_str = raw_str.replace(',', '')
        try:
            numbers.append({
                "match": raw_str,
                "value": float(clean_str),
                "start": match.start(),
                "end": match.end(),
            })
        except ValueError:
            pass
    return numbers


def _norm_str(value):
    if value is None:
        return None
    return str(value).strip().lower()


def _format_number(value):
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int) or (isinstance(value, float) and value.is_integer()):
        return f"{int(value):,}"
    formatted = f"{float(value):,.4f}".rstrip('0').rstrip('.')
    return formatted


def _format_value_with_unit(fact):
    formatted_num = _format_number(fact["value"])
    unit = fact.get("unit") or ""
    if unit == "percent":
        return f"{formatted_num}%"
    if unit:
        return f"{formatted_num} {unit}"
    return formatted_num


def _extract_column_tokens(facts):
    """Collect distinct column names referenced in the registry."""
    cols = set()
    for fact in facts:
        col = fact.get("column")
        if col and col != "__dataset__":
            cols.add(str(col))
        meta = fact.get("metadata") or {}
        for key in ("col1", "col2"):
            if meta.get(key):
                cols.add(str(meta[key]))
    return cols


def _fact_column_components(fact):
    """Return all column names legitimately associated with a fact."""
    components = set()
    col = fact.get("column")
    if col:
        components.add(str(col).lower())
        if " vs " in str(col):
            for part in str(col).split(" vs "):
                components.add(part.strip().lower())
    meta = fact.get("metadata") or {}
    for key in ("col1", "col2"):
        if meta.get(key):
            components.add(str(meta[key]).lower())
    return components


def _contains_term(text_lower, term):
    escaped = re.escape(term.lower())
    return re.search(rf'(?<![a-z0-9_]){escaped}(?![a-z0-9_])', text_lower) is not None


def _validate_claim_schema(claim):
    """Ensure required claim fields are present and well-typed."""
    errors = []
    for required_field in ("fact_id", "metric", "column", "unit", "interpretation"):
        if required_field not in claim:
            errors.append(f"Missing required claim field '{required_field}'.")
            continue
        val = claim[required_field]
        if not isinstance(val, str) or not val.strip():
            errors.append(
                f"Malformed claim field '{required_field}': expected a non-empty string."
            )

    for optional_field in ("group", "reporting_period", "section"):
        if optional_field in claim and claim[optional_field] is not None:
            if not isinstance(claim[optional_field], str) or not claim[optional_field].strip():
                errors.append(
                    f"Malformed claim field '{optional_field}': expected a string or null."
                )

    return errors


def _check_metric_consistency(claim, fact, interpretation):
    errors = []
    fact_metric = _norm_str(fact.get("metric"))
    claim_metric = claim.get("metric")
    if isinstance(claim_metric, str) and claim_metric.strip():
        if _norm_str(claim_metric) != fact_metric:
            errors.append(
                f"Metric mismatch: claimed '{claim_metric}', expected '{fact.get('metric')}'."
            )

    text_lower = interpretation.lower()
    own_patterns = _METRIC_EXCLUSIVE_KEYWORDS.get(fact_metric, ())
    mentions_own = any(re.search(pat, text_lower) for pat in own_patterns)

    if not mentions_own and fact_metric in _METRIC_EXCLUSIVE_KEYWORDS:
        for other_metric, patterns in _METRIC_EXCLUSIVE_KEYWORDS.items():
            if other_metric == fact_metric:
                continue
            if set(patterns) & set(own_patterns):
                continue
            if any(re.search(pat, text_lower) for pat in patterns):
                errors.append(
                    f"Interpretation references conflicting metric '{other_metric}' for fact metric '{fact.get('metric')}'."
                )
                break

    return errors


def _check_column_consistency(claim, fact, interpretation, known_columns):
    errors = []
    fact_col = _norm_str(fact.get("column"))
    claim_col = claim.get("column")
    if isinstance(claim_col, str) and claim_col.strip():
        if _norm_str(claim_col) != fact_col:
            errors.append(
                f"Column mismatch: claimed '{claim_col}', expected '{fact.get('column')}'."
            )

    text_lower = interpretation.lower()
    allowed_cols = _fact_column_components(fact)
    if "__dataset__" not in allowed_cols:
        other_mentioned = [
            col for col in known_columns
            if col.lower() not in allowed_cols and _contains_term(text_lower, col)
        ]
        if other_mentioned:
            errors.append(
                f"Column mismatch or unsupported cross-column reference in interpretation: "
                f"mentions {other_mentioned}, expected '{fact.get('column')}'."
            )

    return errors


def _check_group_consistency(claim, fact, interpretation, facts):
    errors = []
    fact_group = fact.get("group")
    claim_group = claim.get("group")

    if fact_group is not None:
        if not isinstance(claim_group, str) or _norm_str(claim_group) != _norm_str(fact_group):
            errors.append(
                f"Group mismatch: claimed '{claim_group}', expected '{fact_group}'."
            )
    elif claim_group is not None:
        errors.append(
            f"Unexpected group '{claim_group}' for ungrouped fact '{fact.get('fact_id')}'."
        )

    if fact_group is not None:
        text_lower = interpretation.lower()
        sibling_groups = {
            str(f["group"])
            for f in facts
            if f.get("group")
            and _norm_str(f.get("column")) == _norm_str(fact.get("column"))
            and _norm_str(f.get("group")) != _norm_str(fact_group)
        }
        conflicting = [g for g in sibling_groups if _contains_term(text_lower, g)]
        if conflicting and not _contains_term(text_lower, str(fact_group)):
            errors.append(
                f"Group mismatch in interpretation: mentions {conflicting}, expected '{fact_group}'."
            )

    return errors


def _check_reporting_period_consistency(claim, fact, interpretation, known_periods):
    errors = []
    fact_period = fact.get("reporting_period")
    claim_period = claim.get("reporting_period")
    text_lower = interpretation.lower()

    if fact_period is not None:
        if not isinstance(claim_period, str) or _norm_str(claim_period) != _norm_str(fact_period):
            errors.append(
                f"Reporting period mismatch: claimed '{claim_period}', expected '{fact_period}'."
            )
        period_lower = str(fact_period).lower()
        if period_lower.startswith("first_half") and "second_half" not in period_lower:
            if re.search(r"\bsecond[\s_-]+half\b", text_lower) and not re.search(r"\bfirst[\s_-]+half\b", text_lower):
                errors.append(
                    f"Reporting period contradiction: mentions second half for '{fact_period}'."
                )
        elif period_lower.startswith("second_half"):
            if re.search(r"\bfirst[\s_-]+half\b", text_lower) and not re.search(r"\bsecond[\s_-]+half\b", text_lower):
                errors.append(
                    f"Reporting period contradiction: mentions first half for '{fact_period}'."
                )

        other_periods = [
            p for p in known_periods
            if _norm_str(p) != _norm_str(fact_period) and _contains_term(text_lower, p)
        ]
        if other_periods:
            errors.append(
                f"Reporting period contradiction in interpretation: mentions {other_periods}, expected '{fact_period}'."
            )
    elif claim_period is not None:
        errors.append(
            f"Unexpected reporting_period '{claim_period}' for non-periodic fact '{fact.get('fact_id')}'."
        )

    return errors


def _check_unit_consistency(claim, fact, interpretation):
    errors = []
    fact_unit = _norm_str(fact.get("unit"))
    claim_unit = claim.get("unit")
    if isinstance(claim_unit, str) and claim_unit.strip():
        if _norm_str(claim_unit) != fact_unit:
            errors.append(
                f"Unit mismatch: claimed '{claim_unit}', expected '{fact.get('unit')}'."
            )

    text_lower = interpretation.lower()
    fact_unit_upper = str(fact.get("unit") or "").upper()
    for currency, patterns in _CURRENCY_UNIT_PATTERNS.items():
        if currency == fact_unit_upper:
            continue
        if any(re.search(pat, text_lower) for pat in patterns):
            errors.append(
                f"Unit mismatch in interpretation: mentions {currency} while fact unit is '{fact.get('unit')}'."
            )
            break

    if fact_unit != "percent" and fact_unit not in ("correlation_r", "correlation_r_delta"):
        if re.search(r"(?:%|\bpercent(?:age)?\b)", text_lower):
            errors.append(
                f"Unit mismatch in interpretation: mentions percentage while fact unit is '{fact.get('unit')}'."
            )

    return errors


def _check_interpretation_against_evidence(fact, interpretation):
    """
    Validate all numbers inside `interpretation` (without any 0-10 exemption)
    and check directional/qualitative consistency with the fact value.
    """
    errors = []
    raw_val = fact.get("value")
    if raw_val is None or isinstance(raw_val, bool):
        return [f"Fact '{fact.get('fact_id')}' has a missing or non-numeric value."]
    try:
        fact_value = float(raw_val)
    except (TypeError, ValueError):
        return [f"Fact '{fact.get('fact_id')}' has an invalid numeric value '{raw_val}'."]

    # 1. Strict numeric verification (no 0-10 exception)
    for num_info in extract_numbers_from_text(interpretation):
        if abs(num_info["value"] - fact_value) > 1e-4:
            errors.append(
                f"Unverified or mismatched number '{num_info['match']}' in interpretation "
                f"(expected {fact['value']} for {fact['fact_id']})."
            )

    # 2. Directional / semantic & qualitative consistency checks
    text_lower = interpretation.lower()
    metric = _norm_str(fact.get("metric"))

    # Disallow causal assertions on statistical/correlational evidence
    if re.search(
        r"\b(?:causes?|caused\s+by|proves?\s+causation|directly\s+causes?|leads?\s+to\s+higher|drives?\s+up)\b",
        text_lower,
    ):
        errors.append(
            f"Unsupported causal claim in interpretation for observational metric '{fact.get('metric')}'."
        )

    # Disallow temporal/forecasting claims on static non-periodic facts
    if fact.get("reporting_period") is None and not str(metric).startswith("segment"):
        if re.search(
            r"\b(?:over\s+time|year-over-year|month-over-month|upward\s+trend|downward\s+trend|"
            r"will\s+continue\s+to|forecast(?:ed|s)?|grew\s+compared\s+to\s+last)\b",
            text_lower,
        ):
            errors.append(
                f"Unsupported temporal/trend claim for non-temporal fact '{fact.get('fact_id')}'."
            )

    if metric in ("pearson_r", "spearman_r", "segment1_pearson_r", "segment2_pearson_r"):
        if fact_value > 0 and re.search(r"\b(?:negative(?:ly)?\s+correlat|inversely\s+correlat)\w*", text_lower):
            errors.append(
                f"Interpretation claims negative correlation, but {metric} is positive ({fact['value']})."
            )
        if fact_value < 0 and re.search(r"\b(?:positive(?:ly)?\s+correlat|directly\s+correlat)\w*", text_lower):
            errors.append(
                f"Interpretation claims positive correlation, but {metric} is negative ({fact['value']})."
            )
        if abs(fact_value) >= 0.5 and re.search(r"\b(?:no\s+correlation|negligible\s+correlation|uncorrelated|weak\s+correlation)\b", text_lower):
            errors.append(
                f"Interpretation understates correlation as weak/negligible, but |{metric}| is {abs(fact_value):.4f}."
            )
        if abs(fact_value) < 0.5 and re.search(r"\b(?:very\s+strong|strong|perfect)\s+correlation\b", text_lower):
            errors.append(
                f"Interpretation overstates correlation strength, but |{metric}| is {abs(fact_value):.4f}."
            )
        elif abs(fact_value) < 0.7 and re.search(r"\b(?:very\s+strong|perfect)\s+correlation\b", text_lower):
            errors.append(
                f"Interpretation overstates correlation as very strong/perfect, but |{metric}| is {abs(fact_value):.4f}."
            )
        elif abs(fact_value) < 0.99 and re.search(r"\bperfect\s+correlation\b", text_lower):
            errors.append(
                f"Interpretation claims perfect correlation, but |{metric}| is {abs(fact_value):.4f}."
            )

    elif metric == "segmented_pearson_r_change":
        if fact_value > 0 and re.search(r"\b(?:negative\s+change|declined|decreased|dropped)\b", text_lower):
            errors.append(
                f"Interpretation claims a decline/negative change, but segmented change is +{fact['value']}."
            )
        if fact_value < 0 and re.search(r"\b(?:positive\s+change|increased|grew|rose)\b", text_lower):
            errors.append(
                f"Interpretation claims an increase, but segmented change is {fact['value']}."
            )

    elif metric == "pearson_p_corrected":
        if fact_value >= 0.05 and not re.search(r"\bnot\s+statistically\s+significant\b", text_lower):
            if re.search(r"\bstatistically\s+significant\b", text_lower):
                errors.append(
                    f"Interpretation claims statistical significance, but FDR p-value is {fact['value']} (>= 0.05)."
                )
        if fact_value < 0.05 and re.search(r"\b(?:not\s+statistically\s+significant|insignificant)\b", text_lower):
            errors.append(
                f"Interpretation claims non-significance, but FDR p-value is {fact['value']} (< 0.05)."
            )

    elif metric == "normality_p_value":
        is_normal = (fact.get("metadata") or {}).get("is_normal")
        if is_normal is None:
            is_normal = fact_value > 0.05
        asserts_non_normal = re.search(
            r"\b(?:not\s+normally\s+distributed|non-normal|deviat\w*\s+from\s+normal)\b",
            text_lower,
        )
        asserts_normal = (
            not asserts_non_normal
            and re.search(r"\b(?:normally\s+distributed|follows\s+a\s+normal\s+distribution)\b", text_lower)
        )
        if not is_normal and asserts_normal:
            errors.append(
                f"Interpretation claims normal distribution, but normality_p_value={fact['value']} indicates non-normality."
            )
        if is_normal and asserts_non_normal:
            errors.append(
                f"Interpretation claims non-normality, but normality_p_value={fact['value']} indicates normality."
            )

    elif metric == "skew":
        if fact_value > 0.5 and re.search(r"\b(?:left-skewed|negatively\s+skewed)\b", text_lower):
            errors.append(
                f"Interpretation claims negative/left skew, but skew is +{fact['value']}."
            )
        if fact_value < -0.5 and re.search(r"\b(?:right-skewed|positively\s+skewed)\b", text_lower):
            errors.append(
                f"Interpretation claims positive/right skew, but skew is {fact['value']}."
            )
        if abs(fact_value) <= 0.2 and re.search(r"\b(?:heavily|strongly|highly|extremely)\s+skewed\b", text_lower):
            errors.append(
                f"Interpretation claims heavy skewness, but skew is near symmetric ({fact['value']})."
            )
        if abs(fact_value) >= 1.0 and re.search(r"\b(?:symmetric(?:al)?|unskewed|no\s+skew)\b", text_lower):
            errors.append(
                f"Interpretation claims symmetry, but skew magnitude is {fact['value']}."
            )

    elif metric in ("std", "iqr"):
        if fact_value == 0 and re.search(r"\b(?:high\s+variance|wide\s+spread|widely\s+dispersed|volatile)\b", text_lower):
            errors.append(
                f"Interpretation claims high dispersion, but {metric} is 0."
            )
        if fact_value > 0 and re.search(r"\b(?:zero\s+variance|no\s+variation|completely\s+constant)\b", text_lower):
            errors.append(
                f"Interpretation claims zero variance, but {metric} is {fact['value']}."
            )

    elif metric in ("missing_count", "missing_percent", "outlier_count", "outlier_percent", "multivariate_outlier_count", "multivariate_outlier_percent"):
        if fact_value == 0 and re.search(r"\b(?:many|numerous|high|significant|substantial)\s+(?:missing|outliers)\b", text_lower):
            errors.append(
                f"Interpretation claims substantial {metric}, but observed value is 0."
            )
        if fact_value > 0 and re.search(r"\b(?:no|zero)\s+(?:missing\s+values|outliers)\b|\bfree\s+of\s+outliers\b", text_lower):
            errors.append(
                f"Interpretation claims zero {metric}, but observed value is {fact['value']}."
            )

    return errors


def _render_claim_markdown(claim, fact):
    """Render a verified claim into Markdown with numbers inserted solely by Python."""
    interpretation = str(claim.get("interpretation", "")).strip()
    formatted_num = _format_number(fact["value"])
    unit = fact.get("unit") or ""

    if "{{value}}" in interpretation:
        interpretation = interpretation.replace("{{value}}", formatted_num)
    if "{{unit}}" in interpretation:
        interpretation = interpretation.replace("{{unit}}", unit)

    value_badge = _format_value_with_unit(fact)

    context_parts = []
    if fact.get("group"):
        context_parts.append(f"group: *{fact['group']}*")
    if fact.get("reporting_period"):
        context_parts.append(f"period: *{fact['reporting_period']}*")
    context_str = f", {', '.join(context_parts)}" if context_parts else ""

    col_label = "Dataset" if fact.get("column") == "__dataset__" else fact.get("column")
    return (
        f"- **{col_label}** (*{fact.get('metric')}*{context_str}): "
        f"**{value_badge}** — {interpretation} `[{fact['fact_id']}]`"
    )


def _parse_claims_payload(draft_claims):
    """Normalize Stage 2 output into a dict with a 'claims' list."""
    if isinstance(draft_claims, dict):
        return draft_claims, None
    if isinstance(draft_claims, str):
        cleaned = draft_claims.strip()
        fence_match = re.match(r'^```(?:json)?\s*\n?(.*?)\n?```$', cleaned, re.DOTALL | re.IGNORECASE)
        if fence_match:
            cleaned = fence_match.group(1).strip()
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                return parsed, None
        except json.JSONDecodeError:
            pass
        return None, "Stage 2 output is unstructured text rather than a JSON claims payload."
    return None, "Unsupported Stage 2 payload type."


def validate_report(draft_claims, stats_json):
    """
    Stage 3 - Grounding Validator & Report Renderer

    Validates each structured claim against the Stage 1 evidence registry:
    1. Required fields present and properly typed
    2. Does the fact_id exist?
    3. Does the metric match?
    4. Does the column match?
    5. Is the group correct, when applicable?
    6. Is the reporting_period correct, when applicable?
    7. Does the unit match?
    8. Does the interpretation agree with the evidence (with NO 0-10 exemption)?

    Inserts verified numerical values from the registry into the rendered report.
    """
    if not isinstance(stats_json, dict) or not isinstance(stats_json.get("facts"), list):
        msg = "Invalid or missing 'facts' registry in Stage 1 statistics."
        return {
            "is_valid": False,
            "flags": [{"claim_index": 0, "fact_id": None, "reasons": [msg]}],
            "verified_claims": [],
            "validated_text": f"<mark class='unverified' title='{html.escape(msg, quote=True)}'>{html.escape(msg)}</mark>",
        }

    facts = stats_json["facts"]
    facts_by_id = {
        fact["fact_id"]: fact
        for fact in facts
        if isinstance(fact, dict) and isinstance(fact.get("fact_id"), str)
    }
    known_columns = _extract_column_tokens(facts)
    known_periods = {
        str(f["reporting_period"])
        for f in facts
        if isinstance(f, dict) and f.get("reporting_period")
    }

    payload, parse_error = _parse_claims_payload(draft_claims)
    if parse_error is not None or not isinstance(payload.get("claims"), list):
        msg = parse_error or "Missing 'claims' list in Stage 2 output."
        raw_preview = str(draft_claims)
        return {
            "is_valid": False,
            "flags": [{"claim_index": 0, "fact_id": None, "reasons": [msg]}],
            "verified_claims": [],
            "validated_text": (
                f"<mark class='unverified' title='{html.escape(msg, quote=True)}'>"
                f"{html.escape(raw_preview)}</mark>"
            ),
        }

    claims = payload["claims"]
    report_title = payload.get("report_title") or "Verified Analytical Report"

    verified_claims = []
    flags = []
    sections = {}

    for idx, claim in enumerate(claims):
        if not isinstance(claim, dict):
            flags.append({
                "claim_index": idx,
                "fact_id": None,
                "reasons": ["Claim entry is not a JSON object."],
                "interpretation": str(claim),
            })
            continue

        raw_fact_id = claim.get("fact_id")
        raw_interp = claim.get("interpretation")
        safe_fact_id = raw_fact_id if isinstance(raw_fact_id, str) else str(raw_fact_id)
        interpretation = raw_interp.strip() if isinstance(raw_interp, str) else ""

        schema_errors = _validate_claim_schema(claim)

        if not isinstance(raw_fact_id, str) or not raw_fact_id.strip() or raw_fact_id not in facts_by_id:
            if not any("fact_id" in err for err in schema_errors):
                schema_errors.append(f"Unknown or missing fact_id '{raw_fact_id}'.")
            flags.append({
                "claim_index": idx,
                "fact_id": safe_fact_id if raw_fact_id is not None else None,
                "reasons": schema_errors,
                "interpretation": interpretation or str(raw_interp or ""),
            })
            continue

        fact = facts_by_id[raw_fact_id]
        errors = list(schema_errors)

        errors.extend(_check_metric_consistency(claim, fact, interpretation))
        errors.extend(_check_column_consistency(claim, fact, interpretation, known_columns))
        errors.extend(_check_group_consistency(claim, fact, interpretation, facts))
        errors.extend(_check_reporting_period_consistency(claim, fact, interpretation, known_periods))
        errors.extend(_check_unit_consistency(claim, fact, interpretation))
        errors.extend(_check_interpretation_against_evidence(fact, interpretation))

        if errors:
            flags.append({
                "claim_index": idx,
                "fact_id": raw_fact_id,
                "reasons": errors,
                "interpretation": interpretation or str(raw_interp or ""),
            })
            continue

        section = str(claim.get("section") or "Key Findings")
        rendered_line = _render_claim_markdown(claim, fact)
        sections.setdefault(section, []).append(rendered_line)
        verified_claims.append({
            "fact_id": raw_fact_id,
            "metric": fact["metric"],
            "column": fact["column"],
            "value": fact["value"],
            "unit": fact["unit"],
            "group": fact.get("group"),
            "reporting_period": fact.get("reporting_period"),
            "section": section,
            "interpretation": interpretation,
        })

    if not claims:
        flags.append({
            "claim_index": 0,
            "fact_id": None,
            "reasons": ["Stage 2 returned zero claims."],
        })

    md_parts = [f"# {report_title}"]
    for section_name, lines in sections.items():
        md_parts.append(f"\n## {section_name}\n" + "\n".join(lines))

    if flags:
        rejected_lines = []
        for flag in flags:
            reason_text = "; ".join(flag["reasons"])
            preview = flag.get("interpretation") or "(no interpretation)"
            fact_label = flag.get("fact_id") or "unknown"
            rejected_lines.append(
                f"- <mark class='unverified' title='{html.escape(reason_text, quote=True)}'>"
                f"[{html.escape(str(fact_label))}] {html.escape(str(preview))}</mark> — *{html.escape(reason_text)}*"
            )
        md_parts.append("\n## Rejected / Unverified Claims\n" + "\n".join(rejected_lines))

    validated_text = "\n".join(md_parts)

    return {
        "is_valid": len(flags) == 0 and len(verified_claims) > 0,
        "flags": flags,
        "verified_claims": verified_claims,
        "validated_text": validated_text,
    }
