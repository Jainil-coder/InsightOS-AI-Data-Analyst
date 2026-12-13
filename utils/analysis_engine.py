import json
import re

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from google.genai import types

from utils.gemini_client import get_gemini_client, MODEL
from utils.prompts import SYSTEM_PROMPT, build_analysis_prompt


sns.set_theme(style="whitegrid")


ANALYSIS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "reasoning_summary": {"type": "STRING"},
        "analysis_tasks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "operation": {
                        "type": "STRING",
                        "enum": [
                            "summary", "missing_values", "duplicates",
                            "correlation", "histogram", "boxplot",
                            "countplot", "scatter", "bar", "line",
                            "groupby", "outliers", "value_counts"
                        ]
                    },
                    "x_column": {"type": ["STRING", "NULL"]},
                    "y_column": {"type": ["STRING", "NULL"]},
                    "group_column": {"type": ["STRING", "NULL"]},
                    "aggregation": {
                        "type": "STRING",
                        "enum": ["sum", "mean", "median", "count"]
                    },
                    "title": {"type": "STRING"}
                },
                "required": [
                    "operation", "x_column", "y_column",
                    "group_column", "aggregation", "title"
                ]
            }
        }
    },
    "required": ["reasoning_summary", "analysis_tasks"]
}

ALLOWED_OPERATIONS = {
    "summary", "missing_values", "duplicates", "correlation",
    "histogram", "boxplot", "countplot", "scatter", "bar",
    "line", "groupby", "outliers", "value_counts"
}
ALLOWED_AGGREGATIONS = {"sum", "mean", "median", "count"}


def _normalise_name(value):
    """Normalise a column label for forgiving name matching."""
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _find_column_by_name(df, candidates):
    """Return the first existing column matching a list of aliases."""
    lookup = {_normalise_name(column): column for column in df.columns}
    for candidate in candidates:
        match = lookup.get(_normalise_name(candidate))
        if match is not None:
            return match
    return None


def _column_mentioned_in_text(df, text, numeric_only=False):
    """Find a column whose name or common alias is mentioned in text."""
    normalised_text = _normalise_name(text)
    columns = list(df.columns)

    # Prefer longer names to avoid matching a short name inside a longer one.
    for column in sorted(columns, key=lambda c: len(_normalise_name(c)), reverse=True):
        name = _normalise_name(column)
        if len(name) >= 3 and name in normalised_text:
            if not numeric_only or pd.api.types.is_numeric_dtype(df[column]):
                return column

    aliases = {
        "sellingprice": ["selling price", "sale price", "vehicle price", "price"],
        "make": ["manufacturer", "brand", "vehicle make"],
        "model": ["vehicle model"],
        "odometer": ["mileage", "distance driven"]
    }
    for actual, phrases in aliases.items():
        if any(_normalise_name(phrase) in normalised_text for phrase in phrases):
            match = _find_column_by_name(df, [actual])
            if match is not None:
                if not numeric_only or pd.api.types.is_numeric_dtype(df[match]):
                    return match
    return None


def _infer_groupby_columns(df, task, question=""):
    """
    Repair incomplete groupby plans.

    Example: for 'Average Selling Price by Make', infer:
      group_column = make
      y_column = sellingprice
      aggregation = mean
    """
    title = str(task.get("title") or "")
    combined_text = "{} {}".format(question, title)
    group_col = task.get("group_column") or task.get("x_column")
    y_col = task.get("y_column")

    if group_col not in df.columns if group_col is not None else False:
        group_col = None
    if y_col not in df.columns if y_col is not None else False:
        y_col = None

    if group_col is None:
        # The phrase following "by" is the strongest grouping clue.
        by_match = re.search(r"\bby\s+(.+?)(?:\s+(?:and|with|for|using)\b|$)", title, re.I)
        if by_match:
            group_phrase = by_match.group(1).strip(" .,:;")
            group_col = _column_mentioned_in_text(df, group_phrase)

    if group_col is None:
        group_col = _column_mentioned_in_text(df, combined_text)

    if y_col is None:
        y_col = _column_mentioned_in_text(df, combined_text, numeric_only=True)

    # Common business metric aliases are useful when the model omitted y_column.
    if y_col is None:
        y_col = _find_column_by_name(
            df,
            ["sellingprice", "selling_price", "sale_price", "price", "revenue", "sales"]
        )

    if y_col is None:
        numeric_columns = df.select_dtypes(include=np.number).columns.tolist()
        if len(numeric_columns) == 1:
            y_col = numeric_columns[0]

    if group_col is None:
        categorical_columns = df.select_dtypes(
            include=["object", "category", "bool"]
        ).columns.tolist()
        if len(categorical_columns) == 1:
            group_col = categorical_columns[0]

    task["group_column"] = group_col
    task["y_column"] = y_col
    task["x_column"] = task.get("x_column") or group_col

    title_lower = title.lower()
    if any(word in title_lower for word in ("average", "mean", "avg")):
        task["aggregation"] = "mean"
    elif "median" in title_lower:
        task["aggregation"] = "median"
    elif "total" in title_lower or "sum" in title_lower:
        task["aggregation"] = "sum"
    elif task.get("aggregation") not in ALLOWED_AGGREGATIONS:
        task["aggregation"] = "mean"

    return task


def _normalise_task(df, task, question=""):
    """Validate and repair the columns in an individual analysis task."""
    task = dict(task)
    operation = task.get("operation")

    for field in ("x_column", "y_column", "group_column"):
        value = task.get(field)
        if value is not None and value not in df.columns:
            task[field] = None

    if operation == "groupby":
        task = _infer_groupby_columns(df, task, question)

    if task.get("aggregation") not in ALLOWED_AGGREGATIONS:
        task["aggregation"] = "mean"

    if not task.get("title"):
        task["title"] = operation.replace("_", " ").title()

    return task


def create_plan(question, df):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Please provide a valid analytical question.")
    if df is None or df.empty:
        raise ValueError("The dataset is empty.")

    metadata = get_dataset_metadata(df)
    prompt = build_analysis_prompt(
        question,
        json.dumps(metadata, indent=2, default=str)
    )

    gemini = get_gemini_client()
    response = gemini.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_json_schema=ANALYSIS_SCHEMA,
            temperature=0.1
        )
    )

    if not response or not response.text:
        raise ValueError("Gemini could not generate an analysis plan. Please try again.")

    try:
        plan = json.loads(response.text)
    except json.JSONDecodeError as exc:
        raise ValueError("Gemini returned an invalid JSON analysis plan.") from exc

    if not isinstance(plan, dict):
        raise ValueError("The generated analysis plan must be a JSON object.")
    if not isinstance(plan.get("reasoning_summary"), str):
        raise ValueError("The analysis plan is missing its reasoning summary.")

    tasks = plan.get("analysis_tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("Gemini did not generate any valid analysis tasks.")

    tasks = tasks[:5]
    normalised_tasks = []

    for index, task in enumerate(tasks, start=1):
        if not isinstance(task, dict):
            raise ValueError("Analysis task {} is not a valid object.".format(index))

        operation = task.get("operation")
        if operation not in ALLOWED_OPERATIONS:
            raise ValueError(
                "Unsupported analysis operation in task {}: {}".format(index, operation)
            )

        task = _normalise_task(df, task, question)

        for field in ("x_column", "y_column", "group_column"):
            column = task.get(field)
            if column is not None and column not in df.columns:
                raise ValueError(
                    "Invalid column '{}' in analysis task {}.".format(column, index)
                )

        normalised_tasks.append(task)

    plan["analysis_tasks"] = normalised_tasks
    return plan


def get_dataset_metadata(df):
    metadata = {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "column_details": {}
    }

    for col in df.columns:
        metadata["column_details"][str(col)] = {
            "dtype": str(df[col].dtype),
            "unique_values": int(df[col].nunique()),
            "missing_values": int(df[col].isna().sum()),
            "sample_values": df[col].dropna().head(5).astype(str).tolist()
        }

    return metadata


def get_eda_summary(df):
    numeric_cols = df.select_dtypes(include=np.number).columns.tolist()
    categorical_cols = df.select_dtypes(
        include=["object", "category", "bool"]
    ).columns.tolist()

    summary = {
        "shape": tuple(df.shape),
        "duplicates": int(df.duplicated().sum()),
        "missing_values": df.isna().sum().to_dict(),
        "numeric_summary": {},
        "categorical_summary": {}
    }

    if numeric_cols:
        summary["numeric_summary"] = df[numeric_cols].describe().round(2).to_dict()

    for col in categorical_cols:
        summary["categorical_summary"][col] = (
            df[col].value_counts(dropna=False).head(10).to_dict()
        )

    return summary


def execute_task(df, task):
    if df is None or df.empty:
        raise ValueError("Cannot analyse an empty dataset.")

    task = _normalise_task(df, task)
    operation = task["operation"]
    x_col = task.get("x_column")
    y_col = task.get("y_column")
    group_col = task.get("group_column")
    agg = task.get("aggregation", "mean")
    title = task.get("title") or operation.replace("_", " ").title()

    result = None
    fig = None

    if operation == "summary":
        numeric_cols = df.select_dtypes(include=np.number).columns.tolist()
        if numeric_cols:
            result = df[numeric_cols].describe().T.round(2)
        else:
            result = {"message": "No numerical columns are available for summary statistics."}

    elif operation == "missing_values":
        missing = df.isna().sum()
        result = {
            "total_missing_cells": int(missing.sum()),
            "columns_with_missing_values": {
                str(k): int(v) for k, v in missing[missing > 0].items()
            }
        }
        missing = missing[missing > 0]
        if not missing.empty:
            fig, ax = plt.subplots(figsize=(10, 5))
            sns.barplot(x=missing.index.astype(str), y=missing.values, ax=ax)
            ax.set_title(title)
            ax.set_ylabel("Missing Count")
            ax.tick_params(axis="x", rotation=45)
            fig.tight_layout()

    elif operation == "duplicates":
        result = {"duplicate_rows": int(df.duplicated().sum())}

    elif operation == "correlation":
        numeric = df.select_dtypes(include=np.number)
        if numeric.shape[1] < 2:
            raise ValueError("At least two numerical columns are required for correlation.")
        correlation = numeric.corr()
        result = correlation.round(3).to_dict()
        fig, ax = plt.subplots(figsize=(10, 7))
        sns.heatmap(
            correlation, annot=True, fmt=".2f", cmap="coolwarm",
            center=0, linewidths=0.5, ax=ax
        )
        ax.set_title(title)
        fig.tight_layout()

    elif operation == "histogram":
        if not x_col or not pd.api.types.is_numeric_dtype(df[x_col]):
            raise ValueError("Histogram requires a numerical x_column.")
        values = pd.to_numeric(df[x_col], errors="coerce").dropna()
        if values.empty:
            raise ValueError("No valid numeric values are available for {}.".format(x_col))
        result = {
            "column": x_col,
            "count": int(values.count()),
            "mean": round(float(values.mean()), 2),
            "median": round(float(values.median()), 2),
            "minimum": round(float(values.min()), 2),
            "maximum": round(float(values.max()), 2)
        }
        fig, ax = plt.subplots(figsize=(9, 5))
        sns.histplot(values, kde=True, ax=ax)
        ax.set_title(title)
        ax.set_xlabel(x_col)
        fig.tight_layout()

    elif operation == "boxplot":
        if not x_col:
            raise ValueError("Boxplot requires an x_column.")
        fig, ax = plt.subplots(figsize=(9, 5))
        if y_col:
            if not pd.api.types.is_numeric_dtype(df[y_col]):
                raise ValueError("Boxplot y_column must be numeric.")
            sns.boxplot(data=df, x=x_col, y=y_col, ax=ax)
        else:
            if not pd.api.types.is_numeric_dtype(df[x_col]):
                raise ValueError("Boxplot requires a numerical x_column when y_column is omitted.")
            sns.boxplot(data=df, x=x_col, ax=ax)
        ax.set_title(title)
        fig.tight_layout()
        result = {"message": "Boxplot generated successfully."}

    elif operation == "countplot":
        if not x_col:
            raise ValueError("Countplot requires an x_column.")
        counts = df[x_col].astype("string").fillna("(Missing)").value_counts().head(15)
        result = {str(k): int(v) for k, v in counts.items()}
        fig, ax = plt.subplots(figsize=(10, 5))
        sns.barplot(x=counts.index.astype(str), y=counts.values, ax=ax)
        ax.set_title(title)
        ax.set_ylabel("Record Count")
        ax.tick_params(axis="x", rotation=45)
        fig.tight_layout()

    elif operation == "scatter":
        if not x_col or not y_col:
            raise ValueError("Scatter requires x_column and y_column.")
        if not (
            pd.api.types.is_numeric_dtype(df[x_col])
            and pd.api.types.is_numeric_dtype(df[y_col])
        ):
            raise ValueError("Scatter requires two numerical columns.")
        pair = df[[x_col, y_col]].apply(pd.to_numeric, errors="coerce").dropna()
        if pair.empty:
            raise ValueError("No valid paired numerical values are available.")
        correlation = pair[x_col].corr(pair[y_col])
        result = {
            "x_column": x_col,
            "y_column": y_col,
            "pearson_correlation": (
                round(float(correlation), 3) if pd.notna(correlation) else None
            ),
            "observations": int(len(pair))
        }
        fig, ax = plt.subplots(figsize=(9, 5))
        sns.scatterplot(data=pair, x=x_col, y=y_col, ax=ax, alpha=0.5)
        ax.set_title(title)
        fig.tight_layout()

    elif operation == "bar":
        if not x_col or not y_col:
            raise ValueError("Bar chart requires x_column and y_column.")
        if not pd.api.types.is_numeric_dtype(df[y_col]):
            raise ValueError("Bar chart y_column must be numeric.")
        grouped = (
            df.groupby(x_col, dropna=False)[y_col]
            .agg(agg).sort_values(ascending=False).head(20)
        )
        result = {str(k): round(float(v), 2) for k, v in grouped.items() if pd.notna(v)}
        fig, ax = plt.subplots(figsize=(10, 5))
        grouped.plot(kind="bar", ax=ax)
        ax.set_title(title)
        ax.set_ylabel("{} of {}".format(agg.title(), y_col))
        ax.tick_params(axis="x", rotation=45)
        fig.tight_layout()

    elif operation == "line":
        if not x_col or not y_col:
            raise ValueError("Line chart requires x_column and y_column.")
        dates = pd.to_datetime(df[x_col], errors="coerce")
        values = pd.to_numeric(df[y_col], errors="coerce")
        trend_data = pd.DataFrame({"date": dates, "value": values}).dropna()
        trend = trend_data.groupby("date")["value"].agg(agg).sort_index()
        if trend.empty:
            raise ValueError("No valid date and numerical values were found.")
        result = {
            str(k): round(float(v), 2)
            for k, v in trend.head(1000).items()
            if pd.notna(v)
        }
        fig, ax = plt.subplots(figsize=(11, 5))
        trend.plot(ax=ax, marker="o")
        ax.set_title(title)
        ax.set_xlabel(x_col)
        ax.set_ylabel("{} of {}".format(agg.title(), y_col))
        fig.tight_layout()

    elif operation == "groupby":
        if not group_col or not y_col:
            raise ValueError(
                "Groupby could not identify both a category column and a numeric value column. "
                "Please check the generated analysis plan."
            )
        if not pd.api.types.is_numeric_dtype(df[y_col]):
            raise ValueError("Groupby value column '{}' must be numeric.".format(y_col))

        working = df[[group_col, y_col]].copy()
        working[y_col] = pd.to_numeric(working[y_col], errors="coerce")
        grouped = (
            working.dropna(subset=[y_col])
            .groupby(group_col, dropna=False)[y_col]
            .agg(agg)
            .sort_values(ascending=False)
            .head(20)
        )
        if grouped.empty:
            raise ValueError("No valid values were available for this grouped analysis.")

        result = {
            "group_column": group_col,
            "value_column": y_col,
            "aggregation": agg,
            "groups": [
                {"group": str(k), "value": round(float(v), 2)}
                for k, v in grouped.items() if pd.notna(v)
            ]
        }

        fig, ax = plt.subplots(figsize=(11, 5))
        grouped.plot(kind="bar", ax=ax)
        ax.set_title(title)
        ax.set_xlabel(group_col)
        ax.set_ylabel("{} {}".format(agg.title(), y_col))
        ax.tick_params(axis="x", rotation=45)
        fig.tight_layout()

    elif operation == "outliers":
        if not x_col or not pd.api.types.is_numeric_dtype(df[x_col]):
            raise ValueError("Outlier detection requires a numeric x_column.")
        values = pd.to_numeric(df[x_col], errors="coerce").dropna()
        if values.empty:
            raise ValueError("No valid numerical values found in {}.".format(x_col))
        q1 = values.quantile(0.25)
        q3 = values.quantile(0.75)
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        outlier_count = int(((values < lower) | (values > upper)).sum())
        result = {
            "column": x_col,
            "valid_observations": int(len(values)),
            "lower_bound": round(float(lower), 2),
            "upper_bound": round(float(upper), 2),
            "outlier_count": outlier_count,
            "outlier_percentage": round(outlier_count / len(values) * 100, 2)
        }

    elif operation == "value_counts":
        if not x_col:
            raise ValueError("Value counts requires x_column.")
        counts = df[x_col].astype("string").fillna("(Missing)").value_counts().head(20)
        result = {str(k): int(v) for k, v in counts.items()}

    else:
        raise ValueError("Unsupported operation: {}".format(operation))

    return result, fig
