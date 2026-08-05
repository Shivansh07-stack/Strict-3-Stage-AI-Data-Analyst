import json
import os
from google import genai

def draft_narrative(statistics):
    """
    Drafts an analytical narrative based on the provided statistics.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY environment variable is missing.")
        
    client = genai.Client(api_key=api_key)
    
    prompt = f"""
You are an expert data analyst. I am providing you with a pre-computed statistical profile of a dataset in JSON format.
Your task is to write a comprehensive, easy-to-read analytical report based ON THIS JSON ONLY.

CRITICAL CONSTRAINTS:
1. Every number you state must come from the provided JSON, quoted exactly as given.
2. Do not calculate, estimate, or round anything yourself.
3. Rank your findings by importance. Focus on the most interesting correlations, outliers, and data quality issues.
4. Write the report as prose with numbers embedded.
5. Provide the report in Markdown format.

JSON DATA:
{json.dumps(statistics, indent=2)}
"""

    response = client.models.generate_content(
        model='gemini-2.5-flash',
        contents=prompt,
    )
    
    return response.text
