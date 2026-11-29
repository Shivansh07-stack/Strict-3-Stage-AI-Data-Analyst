from datetime import datetime, timezone
import re
import textwrap


def _sanitize_ascii(text):
    """Normalize text for standard PDF Type1 fonts."""
    if text is None:
        return ""
    replacements = {
        "—": "-",
        "–": "-",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "✓": "[OK]",
        "⚠": "[WARN]",
        "•": "*",
        "₹": "INR ",
    }
    cleaned = str(text)
    for src, dst in replacements.items():
        cleaned = cleaned.replace(src, dst)
    return cleaned.encode("latin-1", errors="replace").decode("latin-1")


def _format_claim_value(claim):
    value = claim.get("value")
    unit = claim.get("unit") or ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, int) or float(value).is_integer():
            num_str = f"{int(value):,}"
        else:
            num_str = f"{float(value):,.4f}".rstrip("0").rstrip(".")
    else:
        num_str = str(value)

    if unit == "percent":
        return f"{num_str}%"
    if unit:
        return f"{num_str} {unit}"
    return num_str


def _collect_report_lines(payload):
    """Build structured sections and lines from verified analysis payload."""
    dataset_name = payload.get("dataset_name") or "dataset.csv"
    stats = payload.get("stats") or {}
    shape = stats.get("dataset_shape") or {}
    dashboard_kpis = (stats.get("dashboard") or {}).get("kpis") or {}
    verified_claims = payload.get("verified_claims") or []
    flags = payload.get("flags") or []
    is_valid = bool(payload.get("is_valid"))
    correlations = stats.get("correlations") or []
    outliers = stats.get("outliers") or {}

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    status_label = (
        f"100% Grounded ({len(verified_claims)} verified claims)"
        if is_valid
        else f"Validation Warnings ({len(flags)} rejected, {len(verified_claims)} verified)"
    )

    sections = {}
    for claim in verified_claims:
        sec = claim.get("section") or "Key Findings"
        sections.setdefault(sec, []).append(claim)

    return {
        "dataset_name": dataset_name,
        "timestamp": timestamp,
        "status_label": status_label,
        "is_valid": is_valid,
        "shape": shape,
        "kpis": dashboard_kpis,
        "sections": sections,
        "correlations": correlations,
        "outliers": outliers,
        "flags": flags,
        "facts_count": len(stats.get("facts") or []),
        "report_validated": payload.get("report_validated") or "",
    }


def _generate_with_fpdf(report_data):
    from fpdf import FPDF

    class ReportPDF(FPDF):
        def header(self):
            self.set_font("Helvetica", "B", 10)
            self.set_text_color(90, 100, 115)
            self.cell(0, 8, "Strict 3-Stage AI Data Analyst - Verified Report", align="L")
            self.ln(8)

        def footer(self):
            self.set_y(-15)
            self.set_font("Helvetica", "", 8)
            self.set_text_color(120, 130, 145)
            self.cell(0, 10, f"Page {self.page_no()}/{{nb}}", align="C")

    pdf = ReportPDF()
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # Title
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(20, 30, 45)
    pdf.cell(0, 10, _sanitize_ascii(f"Analysis Report: {report_data['dataset_name']}"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(80, 90, 105)
    pdf.cell(
        0,
        6,
        _sanitize_ascii(f"Generated: {report_data['timestamp']}   |   Status: {report_data['status_label']}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    # KPI Summary Box
    shape = report_data["shape"]
    kpis = report_data["kpis"]
    rows = kpis.get("rows", shape.get("rows", "-"))
    cols = kpis.get("columns", shape.get("columns", "-"))
    missing_pct = kpis.get("overall_missing_percent", "-")
    corr_count = kpis.get("interesting_correlations", len(report_data["correlations"]))
    uni_outliers = kpis.get("total_univariate_outliers", "-")
    facts_count = kpis.get("facts_count", report_data.get("facts_count", 0))

    pdf.set_fill_color(240, 244, 250)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(20, 30, 45)
    pdf.cell(0, 8, "Dataset Overview", new_x="LMARGIN", new_y="NEXT", fill=True)
    pdf.set_font("Helvetica", "", 10)
    summary_line = (
        f"Rows: {rows}   |   Columns: {cols}   |   Missing Cells: {missing_pct}%   |   "
        f"Significant Correlations: {corr_count}   |   Outliers: {uni_outliers}   |   "
        f"Evidence Facts: {facts_count}"
    )
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, 6, _sanitize_ascii(summary_line), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # Verified Sections
    if report_data["sections"]:
        for section_name, claims in report_data["sections"].items():
            pdf.set_font("Helvetica", "B", 13)
            pdf.set_text_color(31, 111, 235)
            pdf.cell(0, 8, _sanitize_ascii(section_name), new_x="LMARGIN", new_y="NEXT")
            pdf.set_draw_color(210, 218, 228)
            pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
            pdf.ln(3)

            for claim in claims:
                col_label = "Dataset" if claim.get("column") == "__dataset__" else claim.get("column")
                ctx = []
                if claim.get("group"):
                    ctx.append(f"group: {claim['group']}")
                if claim.get("reporting_period"):
                    ctx.append(f"period: {claim['reporting_period']}")
                ctx_str = f" ({', '.join(ctx)})" if ctx else ""

                headline = (
                    f"[{claim.get('fact_id')}] {col_label} - {claim.get('metric')}{ctx_str}: "
                    f"{_format_claim_value(claim)}"
                )
                pdf.set_font("Helvetica", "B", 10)
                pdf.set_text_color(25, 35, 50)
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(pdf.epw, 6, _sanitize_ascii(headline), new_x="LMARGIN", new_y="NEXT")

                pdf.set_font("Helvetica", "", 10)
                pdf.set_text_color(55, 65, 80)
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(pdf.epw, 5.5, _sanitize_ascii(f"  {claim.get('interpretation', '')}"), new_x="LMARGIN", new_y="NEXT")
                pdf.ln(2)
            pdf.ln(2)
    elif report_data["report_validated"]:
        pdf.set_font("Helvetica", "", 10)
        plain = re.sub(r"<[^>]+>", "", report_data["report_validated"])
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 6, _sanitize_ascii(plain), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    # Correlations Table
    if report_data["correlations"]:
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(31, 111, 235)
        pdf.cell(0, 8, "Top Statistically Significant Correlations (FDR-Corrected)", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(235, 240, 247)
        pdf.set_text_color(20, 30, 45)
        pdf.cell(75, 7, "Column Pair", border=1, fill=True)
        pdf.cell(35, 7, "Pearson r", border=1, fill=True)
        pdf.cell(35, 7, "Spearman r", border=1, fill=True)
        pdf.cell(45, 7, "FDR p-value", border=1, fill=True, new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", "", 9)
        for corr in report_data["correlations"][:15]:
            pair = f"{corr.get('col1')} vs {corr.get('col2')}"
            pdf.cell(75, 6, _sanitize_ascii(pair[:36]), border=1)
            pdf.cell(35, 6, _sanitize_ascii(str(corr.get("pearson_r"))), border=1)
            pdf.cell(35, 6, _sanitize_ascii(str(corr.get("spearman_r"))), border=1)
            pdf.cell(45, 6, _sanitize_ascii(str(corr.get("pearson_p_corrected"))), border=1, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    # Rejected Claims
    if report_data["flags"]:
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(200, 45, 45)
        pdf.cell(0, 8, "Rejected / Unverified Claims", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for flag in report_data["flags"]:
            reasons = "; ".join(flag.get("reasons", []))
            line = f"[{flag.get('fact_id') or 'unknown'}] {flag.get('interpretation', '')} -> {reasons}"
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(pdf.epw, 5.5, _sanitize_ascii(line), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

    output = pdf.output()
    return bytes(output)


def _escape_pdf_text(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_minimal_pdf(lines):
    """
    Zero-dependency pure-Python PDF 1.4 writer fallback.
    Produces a valid multi-page PDF with Helvetica text when fpdf2 is absent.
    """
    wrapped = []
    for line in lines:
        if not line:
            wrapped.append("")
        else:
            wrapped.extend(textwrap.wrap(_sanitize_ascii(line), width=88) or [""])

    lines_per_page = 46
    pages = [
        wrapped[i : i + lines_per_page]
        for i in range(0, max(1, len(wrapped)), lines_per_page)
    ]

    objects = []
    # Object 1: Catalog, Object 2: Pages, Object 3: Font (assigned placeholders)
    objects.append("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")

    page_obj_nums = []
    content_obj_nums = []
    next_id = 4
    for _ in pages:
        page_obj_nums.append(next_id)
        content_obj_nums.append(next_id + 1)
        next_id += 2

    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_nums)
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(pages)} >>\nendobj\n")
    objects.append(
        "3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )

    for page_lines, page_id, content_id in zip(pages, page_obj_nums, content_obj_nums):
        stream_cmds = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
        for line in page_lines:
            escaped = _escape_pdf_text(line)
            stream_cmds.append(f"({escaped}) Tj T*")
        stream_cmds.append("ET")
        stream_data = "\n".join(stream_cmds).encode("latin-1", errors="replace")

        objects.append(
            f"{page_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\n"
            f"endobj\n"
        )
        objects.append(
            f"{content_id} 0 obj\n<< /Length {len(stream_data)} >>\nstream\n"
            + stream_data.decode("latin-1")
            + "\nendstream\nendobj\n"
        )

    pdf_parts = [b"%PDF-1.4\n"]
    offsets = [0]
    current_offset = len(pdf_parts[0])
    for obj_str in objects:
        obj_bytes = obj_str.encode("latin-1")
        offsets.append(current_offset)
        pdf_parts.append(obj_bytes)
        current_offset += len(obj_bytes)

    xref_offset = current_offset
    xref_lines = [f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"]
    for offset in offsets[1:]:
        xref_lines.append(f"{offset:010d} 00000 n \n")

    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    )
    pdf_parts.append("".join(xref_lines).encode("latin-1"))
    pdf_parts.append(trailer.encode("latin-1"))
    return b"".join(pdf_parts)


def _generate_fallback_pdf(report_data):
    lines = [
        f"STRICT 3-STAGE AI DATA ANALYST - VERIFIED REPORT",
        f"Dataset: {report_data['dataset_name']}",
        f"Generated: {report_data['timestamp']}",
        f"Grounding Status: {report_data['status_label']}",
        "",
        "--- DATASET OVERVIEW ---",
        f"Rows: {report_data['kpis'].get('rows', report_data['shape'].get('rows', '-'))} | "
        f"Columns: {report_data['kpis'].get('columns', report_data['shape'].get('columns', '-'))} | "
        f"Missing: {report_data['kpis'].get('overall_missing_percent', '-')}%",
        "",
    ]
    for section_name, claims in report_data["sections"].items():
        lines.append(f"=== {section_name.upper()} ===")
        for claim in claims:
            col_label = "Dataset" if claim.get("column") == "__dataset__" else claim.get("column")
            lines.append(
                f"* [{claim.get('fact_id')}] {col_label} ({claim.get('metric')}): {_format_claim_value(claim)}"
            )
            lines.append(f"  {claim.get('interpretation', '')}")
        lines.append("")

    if not report_data["sections"] and report_data["report_validated"]:
        plain = re.sub(r"<[^>]+>", "", report_data["report_validated"])
        lines.extend(plain.splitlines())

    if report_data["flags"]:
        lines.append("=== REJECTED / UNVERIFIED CLAIMS ===")
        for flag in report_data["flags"]:
            reasons = "; ".join(flag.get("reasons", []))
            lines.append(f"* [{flag.get('fact_id') or 'unknown'}] {flag.get('interpretation', '')} ({reasons})")

    return _build_minimal_pdf(lines)


def generate_pdf_report(payload):
    """
    Generate a downloadable PDF report bytes buffer from verified analysis results.
    Uses fpdf2 when installed and falls back to a built-in pure-Python PDF 1.4 writer.
    """
    if not isinstance(payload, dict):
        raise ValueError("PDF export payload must be a JSON object.")

    report_data = _collect_report_lines(payload)
    try:
        import fpdf  # noqa: F401
        return _generate_with_fpdf(report_data)
    except ImportError:
        return _generate_fallback_pdf(report_data)
