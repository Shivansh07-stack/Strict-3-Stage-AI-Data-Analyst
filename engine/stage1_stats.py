import re
import warnings
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import IsolationForest
import statsmodels.stats.multitest as smm

warnings.filterwarnings('ignore')


def round_floats(obj, decimals=4):
    """Recursively round floats in a nested structure for predictable JSON output."""
    if isinstance(obj, (float, np.floating)):
        val = float(obj)
        if np.isnan(val) or np.isinf(val):
            return None
        return round(val, decimals)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, dict):
        return {k: round_floats(v, decimals) for k, v in obj.items()}
    if isinstance(obj, list):
        return [round_floats(x, decimals) for x in obj]
    return obj


def _infer_unit(col_name, dtype):
    """Infer a sensible unit label from a column name and dtype."""
    name = str(col_name).lower()
    currency_patterns = [
        (r'(?:^|[_\s(\[])inr(?:$|[_\s)\]])|rupee', 'INR'),
        (r'(?:^|[_\s(\[])usd(?:$|[_\s)\]])|\$', 'USD'),
        (r'(?:^|[_\s(\[])eur(?:$|[_\s)\]])|€', 'EUR'),
        (r'(?:^|[_\s(\[])gbp(?:$|[_\s)\]])|£', 'GBP'),
    ]
    for pattern, unit in currency_patterns:
        if re.search(pattern, name):
            return unit

    if re.search(r'percent|pct|%', name):
        return 'percent'
    if re.search(r'(?:^|[_\s])(days?)(?:$|[_\s])', name):
        return 'days'
    if re.search(r'(?:^|[_\s])(hours?|hrs?)(?:$|[_\s])', name):
        return 'hours'
    if re.search(r'(?:^|[_\s])(seconds?|secs?)(?:$|[_\s])', name):
        return 'seconds'
    if pd.api.types.is_integer_dtype(dtype) and re.search(
        r'count|num|qty|quantity|returns?|orders?|items?|units?|visits?|clicks?|users?',
        name,
    ):
        return 'count'
    return 'value'


class EvidenceRegistry:
    """Builds sequentially identified statistical facts for downstream grounding."""

    def __init__(self):
        self._facts = []

    def add_fact(
        self,
        metric,
        column,
        value,
        unit,
        group=None,
        reporting_period=None,
        metadata=None,
    ):
        """Register a numeric statistical fact if its value is finite."""
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (float, np.floating)):
            if np.isnan(value) or np.isinf(value):
                return None
            clean_value = round(float(value), 4)
        elif isinstance(value, (int, np.integer)):
            clean_value = int(value)
        else:
            return None

        fact_id = f"fact_{len(self._facts) + 1:03d}"
        fact = {
            "fact_id": fact_id,
            "metric": metric,
            "column": str(column),
            "value": clean_value,
            "unit": unit,
            "group": str(group) if group is not None else None,
            "reporting_period": str(reporting_period) if reporting_period is not None else None,
        }
        if metadata:
            fact["metadata"] = round_floats(metadata, 4)
        self._facts.append(fact)
        return fact

    @property
    def facts(self):
        return self._facts


def process_dataframe(df):
    """
    Stage 1 - Statistics Engine
    Computes descriptive, correlation, temporal, and outlier statistics and
    registers every verifiable numerical finding in `results["facts"]`.
    """
    df = df.copy()
    registry = EvidenceRegistry()
    results = {
        "dataset_shape": {"rows": int(df.shape[0]), "columns": int(df.shape[1])},
        "columns": {},
        "correlations": [],
        "outliers": {},
        "facts": [],
    }

    registry.add_fact("row_count", "__dataset__", int(df.shape[0]), "rows")
    registry.add_fact("column_count", "__dataset__", int(df.shape[1]), "columns")

    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = df.select_dtypes(exclude=[np.number]).columns.tolist()
    datetime_cols = df.select_dtypes(include=['datetime', 'datetimetz']).columns.tolist()

    # Try to infer datetime columns if none detected
    if not datetime_cols:
        for col in list(categorical_cols):
            try:
                temp = pd.to_datetime(df[col], format='mixed', errors='coerce')
                if temp.notnull().sum() > len(temp) * 0.5:
                    df[col] = temp
                    datetime_cols.append(col)
                    categorical_cols.remove(col)
            except Exception:
                pass

    # 1. Univariate profiling
    row_count = df.shape[0]
    for col in df.columns:
        col_data = df[col]
        missing_count = int(col_data.isnull().sum())
        missing_percent = float((missing_count / row_count) * 100) if row_count > 0 else 0.0
        unique_count = int(col_data.nunique())

        col_info = {
            "dtype": str(col_data.dtype),
            "missing_count": missing_count,
            "missing_percent": missing_percent,
            "unique_count": unique_count,
        }

        registry.add_fact("missing_count", col, missing_count, "count")
        registry.add_fact("missing_percent", col, missing_percent, "percent")
        registry.add_fact("unique_count", col, unique_count, "count")

        if col in numeric_cols:
            valid_data = col_data.dropna()
            unit = _infer_unit(col, col_data.dtype)
            if len(valid_data) > 0:
                mean_val = float(valid_data.mean())
                median_val = float(valid_data.median())
                std_val = float(valid_data.std())
                skew_val = float(valid_data.skew())
                kurt_val = float(valid_data.kurtosis())
                iqr_val = float(stats.iqr(valid_data))

                col_info.update({
                    "mean": mean_val,
                    "median": median_val,
                    "std": std_val,
                    "skew": skew_val,
                    "kurtosis": kurt_val,
                    "iqr": iqr_val,
                })

                registry.add_fact("mean", col, mean_val, unit)
                registry.add_fact("median", col, median_val, unit)
                registry.add_fact("std", col, std_val, unit)
                registry.add_fact("skew", col, skew_val, "coefficient")
                registry.add_fact("kurtosis", col, kurt_val, "coefficient")
                registry.add_fact("iqr", col, iqr_val, unit)

                # Normality testing
                if len(valid_data) >= 3:
                    try:
                        if len(valid_data) < 5000:
                            _, p_val = stats.shapiro(
                                valid_data.sample(min(len(valid_data), 4999), random_state=42)
                            )
                        else:
                            _, p_val = stats.normaltest(valid_data)
                        is_normal = bool(p_val > 0.05)
                        col_info["is_normal"] = is_normal
                        col_info["normality_p_value"] = float(p_val)
                        registry.add_fact(
                            "normality_p_value",
                            col,
                            float(p_val),
                            "p_value",
                            metadata={"is_normal": is_normal},
                        )
                    except Exception:
                        pass

        elif col in categorical_cols:
            valid_data = col_data.dropna()
            if len(valid_data) > 0:
                freq = valid_data.value_counts().head(5).to_dict()
                col_info["top_frequencies"] = {str(k): int(v) for k, v in freq.items()}
                col_info["mode"] = str(valid_data.mode().iloc[0])
                for category_val, count_val in col_info["top_frequencies"].items():
                    registry.add_fact(
                        "top_category_count",
                        col,
                        count_val,
                        "count",
                        group=category_val,
                    )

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
                        if np.isnan(pearson_r) or np.isnan(pearson_p):
                            continue

                        record = {
                            "col1": col1,
                            "col2": col2,
                            "pearson_r": float(pearson_r),
                            "pearson_p_raw": float(pearson_p),
                            "spearman_r": float(spearman_r),
                            "spearman_p_raw": float(spearman_p),
                        }
                        corr_records.append(record)
                        p_values.append(pearson_p)
                    except Exception:
                        pass

        # Multiple comparison correction
        if p_values:
            _, pvals_corrected, _, _ = smm.multipletests(p_values, alpha=0.05, method='fdr_bh')
            for idx, record in enumerate(corr_records):
                record["pearson_p_corrected"] = float(pvals_corrected[idx])
                is_interesting = abs(record["pearson_r"]) > 0.3 and record["pearson_p_corrected"] < 0.05
                record["is_interesting"] = bool(is_interesting)

            interesting = [r for r in corr_records if r.get("is_interesting")]
            interesting.sort(key=lambda x: abs(x["pearson_r"]), reverse=True)
            results["correlations"] = interesting[:15]

            for corr in results["correlations"]:
                pair_label = f"{corr['col1']} vs {corr['col2']}"
                pair_meta = {"col1": corr["col1"], "col2": corr["col2"]}
                registry.add_fact(
                    "pearson_r",
                    pair_label,
                    corr["pearson_r"],
                    "correlation_r",
                    metadata=pair_meta,
                )
                registry.add_fact(
                    "pearson_p_corrected",
                    pair_label,
                    corr["pearson_p_corrected"],
                    "p_value",
                    metadata=pair_meta,
                )
                registry.add_fact(
                    "spearman_r",
                    pair_label,
                    corr["spearman_r"],
                    "correlation_r",
                    metadata=pair_meta,
                )

    # 3. Segmented/temporal analysis (Optional, if datetime exists)
    if datetime_cols and len(numeric_cols) >= 2:
        results["segmented_correlations"] = []
        time_col = datetime_cols[0]
        df_sorted = df.sort_values(by=time_col).dropna(subset=[time_col])
        if len(df_sorted) > 10:
            midpoint = len(df_sorted) // 2
            df_h1 = df_sorted.iloc[:midpoint]
            df_h2 = df_sorted.iloc[midpoint:]

            h1_period = f"first_half ({df_h1[time_col].min().date()} to {df_h1[time_col].max().date()})"
            h2_period = f"second_half ({df_h2[time_col].min().date()} to {df_h2[time_col].max().date()})"
            diff_period = f"{h1_period} vs {h2_period}"

            for corr in results.get("correlations", []):
                col1 = corr["col1"]
                col2 = corr["col2"]

                mask1 = df_h1[col1].notnull() & df_h1[col2].notnull()
                r1, _ = (
                    stats.pearsonr(df_h1.loc[mask1, col1], df_h1.loc[mask1, col2])
                    if mask1.sum() > 2
                    else (0.0, 1.0)
                )

                mask2 = df_h2[col1].notnull() & df_h2[col2].notnull()
                r2, _ = (
                    stats.pearsonr(df_h2.loc[mask2, col1], df_h2.loc[mask2, col2])
                    if mask2.sum() > 2
                    else (0.0, 1.0)
                )

                if not np.isnan(r1) and not np.isnan(r2) and abs(r1 - r2) > 0.3:
                    change = float(r2 - r1)
                    pair_label = f"{col1} vs {col2}"
                    results["segmented_correlations"].append({
                        "col1": col1,
                        "col2": col2,
                        "split_col": time_col,
                        "segment1_pearson_r": float(r1),
                        "segment2_pearson_r": float(r2),
                        "change": change,
                    })
                    registry.add_fact(
                        "segment1_pearson_r",
                        pair_label,
                        float(r1),
                        "correlation_r",
                        group=time_col,
                        reporting_period=h1_period,
                    )
                    registry.add_fact(
                        "segment2_pearson_r",
                        pair_label,
                        float(r2),
                        "correlation_r",
                        group=time_col,
                        reporting_period=h2_period,
                    )
                    registry.add_fact(
                        "segmented_pearson_r_change",
                        pair_label,
                        change,
                        "correlation_r_delta",
                        group=time_col,
                        reporting_period=diff_period,
                        metadata={
                            "segment1_pearson_r": float(r1),
                            "segment2_pearson_r": float(r2),
                        },
                    )

    # 4. Univariate Outlier detection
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
                outlier_count = int(len(outliers))
                outlier_pct = float((outlier_count / len(valid_data)) * 100)
                results["outliers"][col] = {
                    "count": outlier_count,
                    "percentage": outlier_pct,
                }
                registry.add_fact("outlier_count", col, outlier_count, "count")
                registry.add_fact("outlier_percent", col, outlier_pct, "percent")

    # 5. Multivariate Outliers
    if len(numeric_cols) >= 2 and len(df) > 50:
        df_num = df[numeric_cols].fillna(df[numeric_cols].median())
        clf = IsolationForest(random_state=42, contamination=0.05)
        preds = clf.fit_predict(df_num)
        outlier_count = int((preds == -1).sum())
        outlier_pct = float((outlier_count / len(df)) * 100)
        results["multivariate_outliers"] = {
            "count": outlier_count,
            "percentage": outlier_pct,
        }
        registry.add_fact("multivariate_outlier_count", "__dataset__", outlier_count, "count")
        registry.add_fact("multivariate_outlier_percent", "__dataset__", outlier_pct, "percent")

    results["facts"] = registry.facts
    results["dashboard"] = _build_dashboard_data(
        df=df,
        numeric_cols=numeric_cols,
        categorical_cols=categorical_cols,
        datetime_cols=datetime_cols,
        results=results,
    )
    return round_floats(results, 4)


def _build_dashboard_data(df, numeric_cols, categorical_cols, datetime_cols, results):
    """Build compact, pre-aggregated chart data for the interactive frontend dashboard."""
    total_cells = int(df.shape[0] * df.shape[1]) if df.shape[0] and df.shape[1] else 0
    total_missing = int(df.isnull().sum().sum()) if total_cells else 0
    overall_missing_pct = float((total_missing / total_cells) * 100) if total_cells else 0.0
    total_uni_outliers = sum(item.get("count", 0) for item in results.get("outliers", {}).values())
    multi_outliers = results.get("multivariate_outliers", {}).get("count", 0)

    kpis = {
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "numeric_columns": len(numeric_cols),
        "categorical_columns": len(categorical_cols),
        "datetime_columns": len(datetime_cols),
        "total_missing_cells": total_missing,
        "overall_missing_percent": overall_missing_pct,
        "interesting_correlations": len(results.get("correlations", [])),
        "total_univariate_outliers": int(total_uni_outliers),
        "multivariate_outliers": int(multi_outliers),
        "facts_count": len(results.get("facts", [])),
    }

    missing_by_column = [
        {
            "column": str(col),
            "missing_count": info["missing_count"],
            "missing_percent": info["missing_percent"],
        }
        for col, info in results.get("columns", {}).items()
    ]
    missing_by_column.sort(key=lambda x: x["missing_percent"], reverse=True)

    distributions = {}
    for col in numeric_cols:
        valid = df[col].dropna()
        if len(valid) == 0:
            continue
        q1 = float(valid.quantile(0.25))
        median = float(valid.median())
        q3 = float(valid.quantile(0.75))
        iqr = q3 - q1
        lower_fence = q1 - 1.5 * iqr
        upper_fence = q3 + 1.5 * iqr
        outlier_info = results.get("outliers", {}).get(col, {"count": 0, "percentage": 0.0})

        bin_count = min(18, max(5, int(np.sqrt(len(valid)))))
        counts, bin_edges = np.histogram(valid.to_numpy(dtype=float), bins=bin_count)
        histogram = []
        for idx in range(len(counts)):
            start = float(bin_edges[idx])
            end = float(bin_edges[idx + 1])
            histogram.append({
                "bin_start": start,
                "bin_end": end,
                "bin_label": f"{start:.2g} – {end:.2g}",
                "count": int(counts[idx]),
            })

        distributions[str(col)] = {
            "histogram": histogram,
            "boxplot": {
                "min": float(valid.min()),
                "q1": q1,
                "median": median,
                "q3": q3,
                "max": float(valid.max()),
                "lower_fence": float(lower_fence),
                "upper_fence": float(upper_fence),
                "outlier_count": outlier_info["count"],
                "outlier_percent": outlier_info["percentage"],
            },
        }

    categorical_breakdowns = {}
    for col in categorical_cols:
        valid = df[col].dropna()
        if len(valid) == 0:
            continue
        vc = valid.astype(str).value_counts().head(10)
        categorical_breakdowns[str(col)] = [
            {"category": str(k), "count": int(v)} for k, v in vc.items()
        ]

    # Full correlation matrix (capped at first 12 numeric cols for heatmap clarity)
    heatmap_cols = numeric_cols[:12]
    correlation_matrix = []
    if len(heatmap_cols) >= 2:
        corr_df = df[heatmap_cols].corr(method="pearson")
        for col_x in heatmap_cols:
            for col_y in heatmap_cols:
                val = corr_df.loc[col_x, col_y]
                correlation_matrix.append({
                    "x": str(col_x),
                    "y": str(col_y),
                    "pearson_r": None if pd.isna(val) else float(val),
                })

    # Capped sample for interactive X vs Y scatter plot
    group_cols = [
        c for c in categorical_cols
        if 1 < df[c].nunique(dropna=True) <= 12
    ][:3]
    scatter_cols = numeric_cols[:12] + group_cols
    scatter_sample = []
    if len(numeric_cols) >= 2 and len(df) > 0:
        sample_df = df[scatter_cols].sample(min(len(df), 400), random_state=42)
        for _, row in sample_df.iterrows():
            item = {}
            for col in scatter_cols:
                val = row[col]
                if pd.isna(val):
                    item[str(col)] = None
                elif col in numeric_cols:
                    item[str(col)] = float(val)
                else:
                    item[str(col)] = str(val)
            scatter_sample.append(item)

    # Time-series summary if a datetime column exists
    time_series = None
    if datetime_cols and numeric_cols:
        time_col = datetime_cols[0]
        ts_df = df[[time_col] + numeric_cols[:8]].dropna(subset=[time_col]).sort_values(time_col)
        if len(ts_df) >= 2:
            if len(ts_df) > 60:
                bucket_idx = np.linspace(0, 59, len(ts_df), dtype=int)
                ts_df = ts_df.assign(_bucket=bucket_idx)
                grouped = ts_df.groupby("_bucket", as_index=False).agg(
                    {time_col: "first", **{c: "mean" for c in numeric_cols[:8]}}
                )
            else:
                grouped = ts_df
            rows_list = []
            for _, row in grouped.iterrows():
                entry = {"timestamp": pd.Timestamp(row[time_col]).isoformat()}
                for c in numeric_cols[:8]:
                    val = row[c]
                    entry[str(c)] = None if pd.isna(val) else float(val)
                rows_list.append(entry)
            time_series = {
                "time_column": str(time_col),
                "numeric_columns": [str(c) for c in numeric_cols[:8]],
                "points": rows_list,
            }

    return {
        "kpis": kpis,
        "numeric_columns": [str(c) for c in numeric_cols],
        "categorical_columns": [str(c) for c in categorical_cols],
        "group_columns": [str(c) for c in group_cols],
        "missing_by_column": missing_by_column,
        "distributions": distributions,
        "categorical_breakdowns": categorical_breakdowns,
        "correlation_matrix": correlation_matrix,
        "scatter_sample": scatter_sample,
        "time_series": time_series,
    }
