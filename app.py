import io
import json
import os
import re
import pandas as pd
# pyrefly: ignore [missing-import]
try:
    import lux
except ImportError:
    lux = None
from flask import Flask, request, jsonify, render_template, send_file
from werkzeug.utils import secure_filename
from engine import process_dataframe, generate_report, validate_report, generate_pdf_report
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/analyze', methods=['POST'])
def analyze():
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400

    if not file.filename.endswith('.csv'):
        return jsonify({"error": "Only CSV files are supported"}), 400

    try:
        df = pd.read_csv(file)

        lux_charts = {}
        if lux is not None:
            try:
                lux_df = df.copy()
                for col in lux_df.columns:
                    if lux_df[col].dtype == 'object':
                        lux_df[col] = lux_df[col].astype(str)

                lux_df.maintain_metadata()

                for category, vis_list in lux_df.recommendation.items():
                    if vis_list:
                        lux_charts[category] = []
                        for vis in vis_list[:4]:  # Limit to top 4 charts per category
                            vl_str = vis.to_vegalite()
                            vl_json_str = vl_str[vl_str.find('{'):]
                            try:
                                spec = json.loads(vl_json_str)
                                spec['width'] = 'container'
                                lux_charts[category].append(spec)
                            except Exception:
                                pass
            except Exception:
                lux_charts = {}

        # Stage 1: Statistics Engine & Evidence Registry
        stats_json = process_dataframe(df)

        # Stage 2: Narration Engine (Structured Evidence-Backed Claims)
        draft_claims = generate_report(stats_json)

        # Stage 3: Grounding Validator & Report Renderer
        validation_results = validate_report(draft_claims, stats_json)

        return jsonify({
            "dataset_name": file.filename,
            "stats": stats_json,
            "facts_count": len(stats_json.get("facts", [])),
            "report_draft": draft_claims,
            "report_validated": validation_results["validated_text"],
            "verified_claims": validation_results["verified_claims"],
            "is_valid": validation_results["is_valid"],
            "flags": validation_results["flags"],
            "lux_charts": lux_charts
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route('/api/export/pdf', methods=['POST'])
def export_pdf():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON payload for PDF export"}), 400

    try:
        pdf_bytes = generate_pdf_report(payload)
        raw_name = payload.get("dataset_name") or "analysis"
        stem = os.path.splitext(secure_filename(raw_name))[0] or "analysis"
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_") or "analysis"
        download_name = f"{stem}_report.pdf"

        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=download_name,
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


if __name__ == '__main__':
    app.run(debug=True, port=5000)
