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
    pattern = r'-?\b\d{1,3}(?:,\d{3})*(?:\.\d+)?\b(?:e[-+]?\d+)?|-?\b\d+\.\d+\b|-?\b\.\d+\b|-?\b\d+\b'
    numbers = []
    for match in re.finditer(pattern, text, flags=re.IGNORECASE):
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


def _check_metric_consistency(claim, fact, interpretation):
    errors = []
    fact_metric = _norm_str(fact.get("metric"))
    if "metric" in claim and claim["metric"] is not None:
        if _norm_str(claim["metric"]) != fact_metric:
            errors.append(
                f"Metric mismatch: claimed '{claim['metric']}', expected '{fact.get('metric')}'."
            )

    text_lower = interpretation.lower()
    own_patterns = _METRIC_EXCLUSIVE_KEYWORDS.get(fact_metric, ())
    mentions_own = any(re.search(pat, text_lower) for pat in own_patterns)

    if not mentions_own and fact_metric in _METRIC_EXCLUSIVE_KEYWORDS:
        for other_metric, patterns in _METRIC_EXCLUSIVE_KEYWORDS.items():
            if other_metric == fact_metric:
                continue
            # Share family terms like "correlation" or "missing" or "outliers"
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
    if "column" in claim and claim["column"] is not None:
        if _norm_str(claim["column"]) != fact_col:
            errors.append(
                f"Column mismatch: claimed '{claim['column']}', expected '{fact.get('column')}'."
            )

    text_lower = interpretation.lower()
    allowed_cols = _fact_column_components(fact)
    if "__dataset__" not in allowed_cols:
        mentions_own_col = any(_contains_term(text_lower, col) for col in allowed_cols)
        if not mentions_own_col:
            other_mentioned = [
                col for col in known_columns
                if col.lower() not in allowed_cols and _contains_term(text_lower, col)
            ]
            if other_mentioned:
                errors.append(
                    f"Column mismatch in interpretation: mentions {other_mentioned}, expected '{fact.get('column')}'."
                )

    return errors


def _check_group_consistency(claim, fact, interpretation, facts):
    errors = []
    fact_group = fact.get("group")
    claim_group = claim.get("group")

    if fact_group is not None:
        if claim_group is None or _norm_str(claim_group) != _norm_str(fact_group):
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
        if not _contains_term(text_lower, str(fact_group)):
            conflicting = [g for g in sibling_groups if _contains_term(text_lower, g)]
            if conflicting:
                errors.append(
                    f"Group mismatch in interpretation: mentions {conflicting}, expected '{fact_group}'."
                )

    return errors


def _check_reporting_period_consistency(claim, fact, interpretation):
    errors = []
    fact_period = fact.get("reporting_period")
    claim_period = claim.get("reporting_period")

    if fact_period is not None:
        if claim_period is None or _norm_str(claim_period) != _norm_str(fact_period):
            errors.append(
                f"Reporting period mismatch: claimed '{claim_period}', expected '{fact_period}'."
            )
        text_lower = interpretation.lower()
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
    elif claim_period is not None:
        errors.append(
            f"Unexpected reporting_period '{claim_period}' for non-periodic fact '{fact.get('fact_id')}'."
        )

    return errors


def _check_unit_consistency(claim, fact, interpretation):
    errors = []
    fact_unit = _norm_str(fact.get("unit"))
    if "unit" in claim and claim["unit"] is not None:
        if _norm_str(claim["unit"]) != fact_unit:
            errors.append(
                f"Unit mismatch: claimed '{claim['unit']}', expected '{fact.get('unit')}'."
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
        if re.search(r"(?:%|percent(?:age)?)", text_lower):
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
    fact_value = float(fact["value"])

    # 1. Strict numeric verification (no 0-10 exception)
    for num_info in extract_numbers_from_text(interpretation):
        if abs(num_info["value"] - fact_value) > 1e-4:
            errors.append(
                f"Unverified or mismatched number '{num_info['match']}' in interpretation "
                f"(expected {fact['value']} for {fact['fact_id']})."
            )

    # 2. Directional / semantic consistency checks
    text_lower = interpretation.lower()
    metric = _norm_str(fact.get("metric"))

    if metric in ("pearson_r", "spearman_r", "segment1_pearson_r", "segment2_pearson_r"):
        if fact_value > 0 and re.search(r"\b(?:negative(?:ly)?\s+correlat|inversely\s+correlat)\w*", text_lower):
            errors.append(
                f"Interpretation claims negative correlation, but {metric} is positive ({fact['value']})."
            )
        if fact_value < 0 and re.search(r"\b(?:positive(?:ly)?\s+correlat|directly\s+correlat)\w*", text_lower):
            errors.append(
                f"Interpretation claims positive correlation, but {metric} is negative ({fact['value']})."
            )
        if abs(fact_value) >= 0.7 and re.search(r"\b(?:no\s+correlation|negligible\s+correlation|uncorrelated)\b", text_lower):
            errors.append(
                f"Interpretation claims negligible/no correlation, but |{metric}| is {abs(fact_value):.4f}."
            )
        if abs(fact_value) < 0.3 and re.search(r"\b(?:very\s+strong|strong|perfect)\s+correlation\b", text_lower):
            errors.append(
                f"Interpretation claims strong correlation, but |{metric}| is {abs(fact_value):.4f}."
            )

    elif metric == "normality_p_value":
        is_normal = fact.get("metadata", {}).get("is_normal")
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
    1. Does the fact_id exist?
    2. Does the metric match?
    3. Does the column match?
    4. Is the group correct, when applicable?
    5. Is the reporting_period correct, when applicable?
    6. Does the unit match?
    7. Does the interpretation agree with the evidence (with NO 0-10 exemption)?

    Inserts verified numerical values from the registry into the rendered report.
    """
    facts = stats_json.get("facts", [])
    facts_by_id = {
        fact["fact_id"]: fact
        for fact in facts
        if isinstance(fact, dict) and "fact_id" in fact
    }
    known_columns = _extract_column_tokens(facts)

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

        fact_id = claim.get("fact_id")
        interpretation = str(claim.get("interpretation") or "").strip()
        errors = []

        if not fact_id or fact_id not in facts_by_id:
            errors.append(f"Unknown or missing fact_id '{fact_id}'.")
            flags.append({
                "claim_index": idx,
                "fact_id": fact_id,
                "reasons": errors,
                "interpretation": interpretation,
            })
            continue

        fact = facts_by_id[fact_id]

        if not interpretation:
            errors.append("Missing interpretation text.")

        errors.extend(_check_metric_consistency(claim, fact, interpretation))
        errors.extend(_check_column_consistency(claim, fact, interpretation, known_columns))
        errors.extend(_check_group_consistency(claim, fact, interpretation, facts))
        errors.extend(_check_reporting_period_consistency(claim, fact, interpretation))
        errors.extend(_check_unit_consistency(claim, fact, interpretation))
        errors.extend(_check_interpretation_against_evidence(fact, interpretation))

        if errors:
            flags.append({
                "claim_index": idx,
                "fact_id": fact_id,
                "reasons": errors,
                "interpretation": interpretation,
            })
            continue

        section = str(claim.get("section") or "Key Findings")
        rendered_line = _render_claim_markdown(claim, fact)
        sections.setdefault(section, []).append(rendered_line)
        verified_claims.append({
            "fact_id": fact_id,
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
