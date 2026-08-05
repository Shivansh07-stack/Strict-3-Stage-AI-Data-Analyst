import pandas as pd
import numpy as np
from scipy import stats
from sklearn.ensemble import IsolationForest
import statsmodels.stats.multitest as smm
import warnings

warnings.filterwarnings('ignore')

def round_floats(obj, decimals=4):
    """Recursively round floats in dictionary to make them predictable for LLM"""
    if isinstance(obj, float):
        if np.isnan(obj) or np.isinf(obj):
            return None
        return round(obj, decimals)
    elif isinstance(obj, dict):
        return {k: round_floats(v, decimals) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [round_floats(x, decimals) for x in obj]
    return obj

def process_dataframe(df):
    """
    Stage 1 - Statistics Engine
    Returns a dictionary of all computed statistics.
    """
    results = {
        "dataset_shape": {"rows": int(df.shape[0]), "columns": int(df.shape[1])},
        "columns": {},
        "correlations": [],
        "outliers": {}
    }
    
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = df.select_dtypes(exclude=[np.number]).columns.tolist()
    datetime_cols = df.select_dtypes(include=['datetime', 'datetimetz']).columns.tolist()
    
    # Try to infer datetime columns if none detected
    if not datetime_cols:
        for col in categorical_cols:
            try:
                # We use strict inference to avoid mistakenly converting string to date
                temp = pd.to_datetime(df[col], format='mixed', errors='coerce')
                if temp.notnull().sum() > len(temp) * 0.5:
                    df[col] = temp
                    datetime_cols.append(col)
                    categorical_cols.remove(col)
            except Exception:
                pass

    # 1. Univariate profiling
    for col in df.columns:
        col_data = df[col]
        missing_count = int(col_data.isnull().sum())
        missing_pct = float(missing_count / df.shape[0])
        unique_count = int(col_data.nunique())
        
        col_info = {
            "dtype": str(col_data.dtype),
            "missing_count": missing_count,
            "missing_percent": missing_pct,
            "unique_count": unique_count
        }
        
        if col in numeric_cols:
            valid_data = col_data.dropna()
            if len(valid_data) > 0:
                col_info.update({
                    "mean": float(valid_data.mean()),
                    "median": float(valid_data.median()),
                    "std": float(valid_data.std()),
                    "skew": float(valid_data.skew()),
                    "kurtosis": float(valid_data.kurtosis()),
                    "iqr": float(stats.iqr(valid_data))
                })
                # Normality testing
                if len(valid_data) >= 3:
                    try:
                        if len(valid_data) < 5000:
                            stat, p = stats.shapiro(valid_data.sample(min(len(valid_data), 4999), random_state=42))
                        else:
                            stat, p = stats.normaltest(valid_data)
                        col_info["is_normal"] = bool(p > 0.05)
                        col_info["normality_p_value"] = float(p)
                    except Exception:
                        pass
        
        elif col in categorical_cols:
            valid_data = col_data.dropna()
            if len(valid_data) > 0:
                freq = valid_data.value_counts().head(5).to_dict()
                col_info["top_frequencies"] = {str(k): int(v) for k, v in freq.items()}
                col_info["mode"] = str(valid_data.mode().iloc[0])
                
        results["columns"][col] = col_info

    # 2. Correlation analysis
    if len(numeric_cols) >= 2:
        corr_records = []
        p_values = []
        
        for i in range(len(numeric_cols)):
            for j in range(i + 1, len(numeric_cols)):
                col1 = numeric_cols[i]
                col2 = numeric_cols[j]
                
                valid_mask = df[col1].notnull() & df[col2].notnull()
                x = df.loc[valid_mask, col1]
                y = df.loc[valid_mask, col2]
                
                if len(x) > 2:
                    try:
                        pearson_r, pearson_p = stats.pearsonr(x, y)
                        spearman_r, spearman_p = stats.spearmanr(x, y)
                        
                        record = {
                            "col1": col1,
                            "col2": col2,
                            "pearson_r": float(pearson_r),
                            "pearson_p_raw": float(pearson_p),
                            "spearman_r": float(spearman_r),
                            "spearman_p_raw": float(spearman_p)
                        }
                        corr_records.append(record)
                        p_values.append(pearson_p)
                    except Exception:
                        pass
                    
        # Multiple comparison correction
        if p_values:
            reject, pvals_corrected, _, _ = smm.multipletests(p_values, alpha=0.05, method='fdr_bh')
            for idx, record in enumerate(corr_records):
                record["pearson_p_corrected"] = float(pvals_corrected[idx])
                is_interesting = abs(record["pearson_r"]) > 0.3 and record["pearson_p_corrected"] < 0.05
                record["is_interesting"] = bool(is_interesting)
                
            results["correlations"] = [r for r in corr_records if r.get("is_interesting")]
            results["correlations"].sort(key=lambda x: abs(x["pearson_r"]), reverse=True)
            results["correlations"] = results["correlations"][:15]

    # 3. Segmented/temporal analysis (Optional, if datetime exists)
    if datetime_cols and len(numeric_cols) >= 2:
        results["segmented_correlations"] = []
        time_col = datetime_cols[0]
        # Sort by time
        df_sorted = df.sort_values(by=time_col).dropna(subset=[time_col])
        if len(df_sorted) > 10:
            # Simple split: two halves
            midpoint = len(df_sorted) // 2
            df_h1 = df_sorted.iloc[:midpoint]
            df_h2 = df_sorted.iloc[midpoint:]
            
            for corr in results.get("correlations", []):
                col1 = corr["col1"]
                col2 = corr["col2"]
                
                # H1
                mask1 = df_h1[col1].notnull() & df_h1[col2].notnull()
                r1, _ = stats.pearsonr(df_h1.loc[mask1, col1], df_h1.loc[mask1, col2]) if mask1.sum() > 2 else (0, 1)
                
                # H2
                mask2 = df_h2[col1].notnull() & df_h2[col2].notnull()
                r2, _ = stats.pearsonr(df_h2.loc[mask2, col1], df_h2.loc[mask2, col2]) if mask2.sum() > 2 else (0, 1)
                
                if abs(r1 - r2) > 0.3: # Meaningful change
                    results["segmented_correlations"].append({
                        "col1": col1,
                        "col2": col2,
                        "split_col": time_col,
                        "segment1_pearson_r": float(r1),
                        "segment2_pearson_r": float(r2),
                        "change": float(r2 - r1)
                    })

    # 4. Outlier detection
    for col in numeric_cols:
        valid_data = df[col].dropna()
        if len(valid_data) > 0:
            q1 = valid_data.quantile(0.25)
            q3 = valid_data.quantile(0.75)
            iqr = q3 - q1
            lower_bound = q1 - 1.5 * iqr
            upper_bound = q3 + 1.5 * iqr
            
            outliers = valid_data[(valid_data < lower_bound) | (valid_data > upper_bound)]
            if len(outliers) > 0:
                results["outliers"][col] = {
                    "count": int(len(outliers)),
                    "percentage": float(len(outliers) / len(valid_data))
                }

    # 5. Multivariate Outliers
    if len(numeric_cols) >= 2 and len(df) > 50:
        df_num = df[numeric_cols].fillna(df[numeric_cols].median())
        clf = IsolationForest(random_state=42, contamination=0.05)
        preds = clf.fit_predict(df_num)
        outlier_count = int((preds == -1).sum())
        results["multivariate_outliers"] = {
            "count": outlier_count,
            "percentage": float(outlier_count / len(df))
        }

    return round_floats(results, 4)
