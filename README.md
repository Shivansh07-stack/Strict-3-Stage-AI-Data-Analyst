# Strict 3-Stage AI Data Analyst

An AI-powered Exploratory Data Analysis (EDA) tool that transforms any CSV dataset into a statistically grounded analytical report.

Unlike conventional AI data analysis tools that often hallucinate statistics or draw unsupported conclusions, this project follows a strict three-stage architecture where every insight is backed by deterministic statistical analysis. The Large Language Model (LLM) never sees the raw dataset. Instead, it generates explanations only from verified statistical results, making every numerical claim transparent and trustworthy.

The result is an AI data analyst that automates the first few hours of exploratory data analysis while maintaining mathematical accuracy and explainability.

---

# Problem Statement

Exploratory Data Analysis (EDA) is one of the most important yet time-consuming phases of any data science workflow.

Before building machine learning models, analysts typically spend hours:

- Understanding the dataset
- Exploring feature distributions
- Finding missing values
- Detecting outliers
- Measuring feature relationships
- Identifying statistically significant correlations
- Discovering hidden trends
- Writing reports to summarize findings

Although Large Language Models can generate readable reports, they aren't statistical engines. When given raw datasets, they can fabricate correlations, misinterpret distributions, or confidently invent numerical values.

That makes them unreliable for professional analytical workflows where every conclusion must be supported by evidence.

---

# Our Solution

Instead of asking AI to perform statistical analysis, this project separates **computation** from **reasoning**.

The pipeline is divided into three independent stages.

## Stage 1 — Deterministic Statistics Engine

A pure Python analysis engine performs all statistical computations directly on the uploaded CSV dataset.

It automatically computes:

- Dataset profiling
- Missing value analysis
- Summary statistics
- Distribution analysis
- Normality testing
- Correlation matrices
- False Discovery Rate (FDR) correction
- Outlier detection
- Feature relationship analysis
- Segmentation statistics

The output is a structured JSON document containing only verified statistical results.

---

## Stage 2 — AI Narration Engine

Instead of sending the dataset to Gemini, only the verified statistics JSON is provided.

The LLM's responsibility is no longer statistical computation. Its only job is to explain the verified findings in natural language.

For example:

> Revenue and Marketing Spend are strongly correlated (r = 0.82). However, this relationship weakens significantly after Q3, suggesting a possible seasonal or operational change worth investigating.

Because the model never receives the raw dataset, every insight originates from verified statistical evidence.

---

## Stage 3 — Grounding Validator

After the report is generated, every numerical value mentioned by the LLM is automatically extracted using regular expressions.

Each extracted value is compared against the original statistical JSON.

If a value cannot be verified, it is:

- Highlighted
- Marked as unsupported
- Prevented from silently appearing in the final report

This additional validation layer helps eliminate unnoticed statistical hallucinations.

---

# Features

- Automatic Exploratory Data Analysis (EDA)
- One-click CSV dataset analysis
- Deterministic statistical computation
- Dataset profiling
- Missing value analysis
- Summary statistics
- Distribution analysis
- Normality testing
- Correlation matrix generation
- False Discovery Rate (FDR) correction
- Outlier detection
- Feature relationship analysis
- Segmentation statistics
- AI-generated analytical reports
- Statistical grounding validation
- Hallucination detection for numerical claims
- Lightweight Flask backend
- Modern Glassmorphism UI

---

# Architecture

```text
                CSV Dataset
                     │
                     ▼
      Stage 1: Statistics Engine
(Python • Pandas • NumPy • SciPy • Statsmodels)
                     │
                     ▼
         Verified Statistics JSON
                     │
                     ▼
      Stage 2: Gemini Narration Engine
                     │
                     ▼
      Human-readable Insight Report
                     │
                     ▼
      Stage 3: Grounding Validator
                     │
                     ▼
      Verified & Trusted Final Report
```

---

# Tech Stack

## Backend

- Python
- Flask

## Data Analysis

- Pandas
- NumPy
- SciPy
- Scikit-learn
- Statsmodels

## Artificial Intelligence

- Google Gemini API

## Frontend

- HTML
- CSS
- JavaScript
- Glassmorphism UI

---

# Project Workflow

1. Upload a CSV dataset.
2. The Statistics Engine performs deterministic statistical analysis.
3. Verified statistics are converted into a structured JSON document.
4. Gemini generates a human-readable analytical report using only the JSON.
5. Every numerical claim is validated against the original statistics.
6. The verified report is displayed to the user.

---

# Why This Project?

Most AI-powered data analysis tools ask an LLM to analyze raw datasets directly. While this produces readable reports, it also introduces a serious problem: the model can hallucinate numbers, exaggerate relationships, or make unsupported claims.

This project takes a different approach.

Instead of replacing statistical analysis with AI, it combines deterministic computation with natural language generation.

Traditional statistical libraries compute reliable mathematical results, while the LLM focuses only on explaining those verified results in plain English.

By separating these responsibilities, the system produces reports that are:

- Explainable
- Reproducible
- Statistically grounded
- Easy to understand
- Resistant to numerical hallucinations

Think of it as automating a data scientist's first few hours on a new dataset without compromising analytical accuracy.

---

# Installation

Clone the repository.

```bash
git clone https://github.com/your-username/data-analyst-agent.git
cd data-analyst-agent
```

Create a virtual environment.

```bash
python -m venv venv
```

Activate it.

### Linux / macOS

```bash
source venv/bin/activate
```

### Windows

```bash
venv\Scripts\activate
```

Install dependencies.

```bash
pip install -r requirements.txt
```

---

# Environment Variables

Create a `.env` file in the project root.

```env
GEMINI_API_KEY=your_google_gemini_api_key
```

---

# Run the Application

```bash
python app.py
```

Open your browser and visit:

```
http://127.0.0.1:5000
```

---

# Usage

1. Start the application.
2. Upload any CSV dataset.
3. Wait while the Statistics Engine performs deterministic analysis.
4. Read the AI-generated analytical report.
5. Review any values highlighted by the Grounding Validator.
6. Download or use the verified insights for further analysis.

---

# Future Improvements

- Interactive visual dashboards
- Time-series analysis support
- Automated feature engineering suggestions
- PDF and PowerPoint report export
- Multi-dataset comparison
- SQL database connectivity
- Support for additional LLM providers
- Natural language dataset querying

---

# License

This project is licensed under the MIT License.
# Strict-3-Stage-AI-Data-Analyst
