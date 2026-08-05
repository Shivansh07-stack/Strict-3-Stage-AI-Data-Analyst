import os
import pandas as pd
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
        
        # Stage 1: Statistics Engine
        stats_json = process_dataframe(df)
        
        # Stage 2: Narration Engine
        draft_report = generate_report(stats_json)
        
        # Stage 3: Grounding Validator
        validation_results = validate_report(draft_report, stats_json)
        
        return jsonify({
            "stats": stats_json,
            "report_draft": draft_report,
            "report_validated": validation_results["validated_text"],
            "is_valid": validation_results["is_valid"],
            "flags": validation_results["flags"]
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, port=5000)
