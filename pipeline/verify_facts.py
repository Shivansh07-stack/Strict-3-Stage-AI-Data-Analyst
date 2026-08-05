import re
import json

def extract_numbers_from_text(text):
    # Matches numbers like 42, -3.14, .5, 1,000.50, 5e-3
    pattern = r'-?\b\d{1,3}(?:,\d{3})*(?:\.\d+)?\b(?:e[-+]?\d+)?|-?\b\d+\.\d+\b|-?\b\.\d+\b|-?\b\d+\b'
    matches = re.finditer(pattern, text)
    numbers = []
    for m in matches:
        raw_str = m.group(0)
        # clean up commas for float conversion
        clean_str = raw_str.replace(',', '')
        try:
            val = float(clean_str)
            numbers.append({
                "match": raw_str,
                "value": val,
                "start": m.start(),
                "end": m.end()
            })
        except ValueError:
            pass
    return numbers

def extract_numbers_from_json(obj):
    numbers = set()
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        numbers.add(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            numbers.update(extract_numbers_from_json(v))
    elif isinstance(obj, list):
        for v in obj:
            numbers.update(extract_numbers_from_json(v))
    return numbers

def fact_check(report_text, statistics):
    """
    Verifies all numerical claims against the original statistics.
    """
    text_numbers = extract_numbers_from_text(report_text)
    json_numbers = extract_numbers_from_json(statistics)
    
    verified_text = report_text
    flags = []
    
    # Process from right to left so indices aren't invalidated
    for number_info in sorted(text_numbers, key=lambda x: x["start"], reverse=True):
        val = number_info["value"]
        
        # Numbers like 0, 1, 2, 3 might appear naturally in text formatting (e.g. "1. First point")
        # Let's skip small integers from being flagged as hallucinatory if they are just formatting
        if val in [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]:
            continue

        is_verified = False
        for j_val in json_numbers:
            if abs(val - j_val) <= 1e-4:
                is_verified = True
                break
        
        if not is_verified:
            flags.append({
                "number": number_info["match"],
                "value": val
            })
            start = number_info["start"]
            end = number_info["end"]
            verified_text = verified_text[:start] + f"<mark class='unverified' title='Unverified number' data-value='{val}'>" + verified_text[start:end] + "</mark>" + verified_text[end:]

    return {
        "is_valid": len(flags) == 0,
        "flags": flags,
        "validated_text": verified_text
    }
