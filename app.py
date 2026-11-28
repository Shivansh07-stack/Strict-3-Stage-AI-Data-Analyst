import os
import uuid
import json
import pandas as pd
# pyrefly: ignore [missing-import]
import lux
from flask import Flask, request, jsonify, render_template
from engine import process_dataframe, generate_report, validate_report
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
        
        lux_df = df.copy()
        for col in lux_df.columns:
            if lux_df[col].dtype == 'object':
                lux_df[col] = lux_df[col].astype(str)
                
        lux_df.maintain_metadata()
        
        lux_charts = {}
        for category, vis_list in lux_df.recommendation.items():
            if vis_list:
                lux_charts[category] = []
                for vis in vis_list[:4]: # Limit to top 4 charts per category
                    vl_str = vis.to_vegalite()
                    vl_json_str = vl_str[vl_str.find('{'):]
                    try:
                        spec = json.loads(vl_json_str)
                        # Ensure responsive width in vega spec
                        spec['width'] = 'container'
                        lux_charts[category].append(spec)
                    except Exception:
                        pass
        
        # Stage 1: Statistics Engine & Evidence Registry
        stats_json = process_dataframe(df)
        
        # Stage 2: Narration Engine (Structured Evidence-Backed Claims)
        draft_claims = generate_report(stats_json)
        
        # Stage 3: Grounding Validator & Report Renderer
        validation_results = validate_report(draft_claims, stats_json)
        
        return jsonify({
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

if __name__ == '__main__':
    app.run(debug=True, port=5000)
