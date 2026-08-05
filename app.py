import os
import pandas as pd
from flask import Flask, request, jsonify, render_template
from pipeline import analyze_data, draft_narrative, fact_check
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
        
        # Stage 1: Data Profiling
        dataset_statistics = analyze_data(df)
        
        # Stage 2: Drafting the Narrative
        draft_report = draft_narrative(dataset_statistics)
        
        # Stage 3: Fact Checking
        fact_check_results = fact_check(draft_report, dataset_statistics)
        
        return jsonify({
            "stats": dataset_statistics,
            "report_draft": draft_report,
            "report_validated": fact_check_results["validated_text"],
            "is_valid": fact_check_results["is_valid"],
            "flags": fact_check_results["flags"]
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, port=5000)
