# 📊 Strict 3-Stage AI Data Analyst

<p align="center">
An AI-powered Exploratory Data Analysis tool that generates statistically grounded insight reports, interactive dashboards, and downloadable PDF reports without allowing LLM hallucinations.
</p>

<p align="center">

![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python)
![Flask](https://img.shields.io/badge/Flask-Backend-black?logo=flask)
![Pandas](https://img.shields.io/badge/Pandas-EDA-150458?logo=pandas)
![Gemini](https://img.shields.io/badge/Google-Gemini-blue?logo=google)
![License](https://img.shields.io/badge/License-MIT-green)

</p>

---

# 📑 Table of Contents

- [Problem](#-problem)
- [Solution](#-solution)
- [Architecture](#-architecture)
- [Features](#-features)
- [Tech Stack](#-tech-stack)
- [Installation](#-installation)
- [Testing](#-testing)
- [Project Structure](#-project-structure)
- [Future Improvements](#-future-improvements)

---

# 🚨 Problem

Most AI data analysis tools send raw datasets directly to an LLM or allow unconstrained numeric text generation.

That creates two major issues:

❌ **Hallucinated statistics** — models invent correlations, significance values, or trends.  
❌ **Context swaps** — a real number from one column or period is attributed to another (e.g., reporting `revenue`'s mean of `1,200` as the mean of `returns`).

---

# 💡 Solution

This project separates **statistical evidence** from **language generation** through a strict 3-stage pipeline:

1. **Stage 1 — Evidence Registry (`engine/stage1_stats.py`)**: Computes all statistics deterministically in Python and assigns every verifiable metric a sequential `fact_id` with `metric`, `column`, `value`, `unit`, and optional `group` / `reporting_period`.
2. **Stage 2 — Evidence-Referenced Narration (`engine/stage2_narration.py`)**: Gemini receives *only* the `facts` registry (never raw CSV rows) and returns structured JSON claims referencing each `fact_id`.
3. **Stage 3 — Context-Aware Grounding Validator & Renderer (`engine/stage3_validation.py`)**: Validates every claim against its cited fact (`fact_id`, required claim schema, `metric`, `column` with cross-column blocking, `group`, `reporting_period`, `unit`, and qualitative/numeric interpretation consistency with **no `0–10` small-number exemption**), and **Python inserts the verified numerical values directly into the final Markdown and PDF reports**.

---

# 🏗 Architecture

```mermaid
flowchart TD

A[CSV Dataset]
-->B[Stage 1<br>Statistics Engine &amp; Evidence Registry]

B-->C[Verified Facts Registry + Dashboard Aggregations]

C-->|Facts Only|D[Stage 2<br>Gemini Structured Claims]

D-->E[Claims JSON]

E-->F[Stage 3<br>Context-Aware Validator &amp; Python Renderer]

F-->G[Grounded Report + PDF Export]
C-->H[Interactive Vega-Lite &amp; Lux Dashboards]
```

---

# ✨ Features

| ✅ | Feature |
|---|---------|
| 📈 | Automated EDA (Univariate, Correlations, Normality, Temporal Splits) |
| 🧾 | Structured Evidence Registry (`fact_id`, `metric`, `column`, `unit`, `group`, `reporting_period`) |
| 🛡️ | Context-Aware Grounding Validator (No `0–10` Exemption) |
| 🔢 | Python-Inserted Verified Numbers in Final Reports |
| 📊 | Interactive Dashboards (KPI Strip, Column Explorer, Correlation Heatmap, Scatter Plot, Outliers, Temporal Trends) |
| 🔍 | Automated Lux Vega-Lite Visual Exploration |
| 📄 | One-Click PDF Report Export (`/api/export/pdf`) |
| 🎯 | Univariate (IQR) & Multivariate (`IsolationForest`) Outlier Detection |
| 📉 | Benjamini–Hochberg FDR Multiple-Comparison Correction |
| ⚡ | Flask Backend with Dark Analytics UI |

---

# 🛠 Tech Stack

| Category | Technologies |
|-----------|--------------|
| Backend | Flask, Python |
| Data Analysis | Pandas, NumPy, SciPy, Statsmodels, Scikit-learn |
| AI | Google Gemini (`google-genai`, `gemini-flash-latest` with fast fallback) |
| Visualizations | Vega-Lite 5, Vega-Embed, Lux (`lux-api`) |
| PDF Export | `fpdf2` (with built-in pure-Python PDF 1.4 fallback) |
| Frontend | HTML, CSS, JavaScript, Marked.js |

---

# ⚙️ Installation

```bash
git clone https://github.com/Shivansh07-stack/Strict-3-Stage-AI-Data-Analyst.git

cd Strict-3-Stage-AI-Data-Analyst

python -m venv venv
# On macOS/Linux:
source venv/bin/activate
# On Windows (PowerShell):
.\venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Create or update `.env`:

```env
GEMINI_API_KEY=YOUR_API_KEY
```

Run the app:

```bash
python app.py
```

Open `http://127.0.0.1:5000` in your browser, upload a `.csv` file, explore the interactive dashboard, and click **Export PDF** to download the verified report.

---

# 🧪 Testing

Run the unit test suite (`25` test cases covering Stage 3 single-fault & multi-fault grounding scenarios, Stage 2 structured claims parsing, PDF export, and Stage 1 evidence registry/dashboard aggregations when scientific dependencies are installed):

```bash
python -m unittest tests/test_grounding_pipeline.py -v
```

### Verified Grounding Scenarios
- Correct fact + correct interpretation → **Pass** (Python inserts verified numbers/units from the registry)
- Unknown `fact_id`, wrong `metric`, wrong `column` (including cross-column leaks), wrong `group`, wrong `reporting_period`, or wrong `unit` → **Reject**
- Reversed correlation direction, overstated correlation strength, causal claims on correlations, false significance (`p >= 0.05`), normality/skew reversals, or ungrounded temporal trends → **Reject**
- Unsupported numbers (including `0–10`, decimals, scientific notation) → **Reject**
- Missing, `null`, or malformed claim fields and multi-fault error combinations → **Reject** with every fault flagged and isolated from verified claims

---

# 📂 Project Structure

```
Strict-3-Stage-AI-Data-Analyst
│
├── app.py                        # Flask routes (/ , /api/analyze , /api/export/pdf)
├── engine/
│   ├── __init__.py               # Lazy exports for pipeline modules
│   ├── stage1_stats.py           # Statistics engine, EvidenceRegistry & dashboard data
│   ├── stage2_narration.py       # Gemini structured claims narration
│   ├── stage3_validation.py      # 7-check grounding validator & Python numeric renderer
│   └── pdf_export.py             # Downloadable PDF report generator
├── templates/
│   └── index.html                # Workspace UI, interactive dashboard & modal
├── static/
│   ├── app.js                    # API integration, Vega-Lite dashboards & PDF download
│   └── style.css                 # Dark analytics theme styling
├── tests/
│   └── test_grounding_pipeline.py
├── requirements.txt
└── README.md
```

---

# 🚀 Future Improvements

- ☁️ SQL database support
- 🧠 Multi-agent reasoning
- 🗣 Natural language querying

---

# 🤝 Contributing

Contributions are welcome!

Fork the repository, create a feature branch, and submit a pull request.

---

# 📜 License

MIT License
