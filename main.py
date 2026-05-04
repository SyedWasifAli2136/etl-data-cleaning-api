from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
import pandas as pd
import numpy as np
import tempfile
from typing import List, Optional
import re
import os

app = FastAPI(title="ETL API - 2 Step Manual / Auto")

# --------------------------
# Helper to read CSV or XLSX
# --------------------------
def read_file(file: UploadFile) -> pd.DataFrame:
    """
    Read either CSV or XLSX file and return DataFrame.
    Determines file type from the filename extension.
    Uses calamine for .xlsx and xlrd for .xls files.
    """
    filename = file.filename.lower()
    
    if filename.endswith('.csv'):
        return pd.read_csv(file.file)
    elif filename.endswith('.xlsx'):
        # Use calamine for .xlsx files (fast and reliable in deployment)
        try:
            return pd.read_excel(file.file, engine='calamine')
        except Exception as e:
            raise ValueError(f"Could not read .xlsx file. Please ensure the file is a valid Excel file: {str(e)}")
    
    elif filename.endswith('.xls'):
        # For older Excel formats, use xlrd
        try:
            return pd.read_excel(file.file, engine='xlrd')
        except Exception as e:
            raise ValueError(f"Could not read .xls file. Please ensure the file is a valid Excel file: {str(e)}")
    else:
        raise ValueError("Unsupported file format. Please upload a CSV, XLS, or XLSX file.")

# --------------------------
# JSON-safe helper
# --------------------------
def fully_json_safe(df: pd.DataFrame):
    def safe_value(x):
        if pd.isnull(x) or x in [np.inf, -np.inf]:
            return None
        elif isinstance(x, (int, float, str, bool)):
            return x
        else:
            return str(x)
    return [{col: safe_value(val) for col, val in row.items()} for _, row in df.iterrows()]

# --------------------------
# Step 1: Check mode and return indices or auto-drop CSV
# --------------------------
@app.post("/etl/check")
async def etl_check(
    file: UploadFile = File(...),
    mode: str = Form(...)
):
    try:
        df = read_file(file)
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": str(e)})

    # Drop fully empty rows
    df = df.dropna(how="all")

    if mode.lower() == "auto":
        # Auto mode: drop rows with any NULL
        df = df.dropna()
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
        df.to_csv(tmp.name, index=False)
        return FileResponse(tmp.name, media_type="text/csv", filename="processed_data.csv")

    elif mode.lower() == "manual":
        # Manual mode: return list of row indices that have NULL
        rows_with_null = df[df.isnull().any(axis=1)].index.tolist()
        return {"rows_with_null": rows_with_null, "total_rows": len(rows_with_null)}

    else:
        return JSONResponse(status_code=400, content={"error": "mode must be 'auto' or 'manual'"})


# --------------------------
# Get row(s) by index
# --------------------------
@app.post("/etl/get_row")
async def get_row(
    file: UploadFile = File(...),
    indices: str = Form(...)  # comma-separated indices
):
    try:
        indices_list = [int(x.strip()) for x in indices.split(",") if x.strip()]
    except ValueError:
        return JSONResponse(status_code=400, content={"error": "Indices must be integers separated by commas"})

    try:
        df = read_file(file)
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": str(e)})

    # Select requested rows
    try:
        selected_rows = df.loc[indices_list]
    except KeyError:
        return JSONResponse(status_code=400, content={"error": "One or more indices not found in file"})

    return {"rows": fully_json_safe(selected_rows)}

# --------------------------
# Step 2: Drop rows by indices and return CSV
# --------------------------
@app.post("/etl/drop_indices")
async def drop_indices(
    file: UploadFile = File(...),
    indices: str = Form(...)
):
    try:
        indices_list = [int(x.strip()) for x in indices.split(",") if x.strip()]
    except ValueError:
        return {"error": "indices must be integers separated by commas"}
    
    try:
        df = read_file(file)
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": str(e)})
    
    df = df.dropna(how="all")  # keep same behavior

    # Drop specified rows
    df = df.drop(index=indices_list, errors='ignore')

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
    df.to_csv(tmp.name, index=False)
    return FileResponse(tmp.name, media_type="text/csv", filename="processed_data.csv")

@app.post("/etl/metadata")
async def get_metadata(file: UploadFile = File(...)):
    try:
        df = read_file(file)
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": str(e)})

    # ── Missing Headers ──────────────────────────────────────────────
    missing_header_cols = [
        col for col in df.columns
        if (
            (isinstance(col, float) and pd.isnull(col)) or
            (isinstance(col, str) and (col.strip() == "" or col.strip().startswith("Unnamed:")))
        )
    ]
    missing_headers_count = len(missing_header_cols)

    # Count ALL incomplete rows BEFORE dropping fully empty ones
    empty_row_indices = set(df[df.isnull().any(axis=1)].index.tolist())

    processed_rows = len(df)
    df = df.dropna(how='all')
    

    # ── Unexpected Columns ────────────────────────────────────────────
    unexpected_columns_count = 0

    # ── Duplicate Rows ────────────────────────────────────────────────
    duplicate_mask = df.duplicated(keep="first")
    duplicate_row_indices = set(df[duplicate_mask].index.tolist())

    # ── Wrong Datatype Rows ───────────────────────────────────────────
    def infer_dominant_type(series: pd.Series):
        non_null = series.dropna()
        if non_null.empty:
            return None
        type_counts = {"int": 0, "float": 0, "bool": 0, "str": 0}
        for val in non_null:
            if isinstance(val, bool):
                type_counts["bool"] += 1
            elif isinstance(val, int):
                type_counts["int"] += 1
            elif isinstance(val, float):
                type_counts["float"] += 1
            else:
                try:
                    int(str(val))
                    type_counts["int"] += 1
                except ValueError:
                    try:
                        float(str(val))
                        type_counts["float"] += 1
                    except ValueError:
                        type_counts["str"] += 1
        return max(type_counts, key=type_counts.get)

    def value_matches_type(val, dominant_type: str) -> bool:
        if pd.isnull(val):
            return True
        s = str(val).strip()
        if dominant_type == "int":
            try:
                int(s)
                return True
            except ValueError:
                return False
        elif dominant_type == "float":
            try:
                float(s)
                return True
            except ValueError:
                return False
        elif dominant_type == "bool":
            return s.lower() in {"true", "false", "1", "0", "yes", "no"}
        else:
            return True

    wrong_dtype_row_indices = set()
    for col in df.columns:
        dominant = infer_dominant_type(df[col])
        if dominant is None or dominant == "str":
            continue
        for idx, val in df[col].items():
            if not value_matches_type(val, dominant):
                wrong_dtype_row_indices.add(idx)

    # ── Date Format Issue Rows ────────────────────────────────────────
    def looks_like_date_col(series: pd.Series) -> bool:
        """Heuristic: >=40% of non-null values parseable as dates."""
        non_null = series.dropna().astype(str)
        if len(non_null) == 0:
            return False
        parsed = pd.to_datetime(non_null, errors="coerce", dayfirst=False)
        ratio = parsed.notna().sum() / len(non_null)
        if ratio < 0.4:
            parsed2 = pd.to_datetime(non_null, errors="coerce", dayfirst=True)
            ratio = parsed2.notna().sum() / len(non_null)
        return ratio >= 0.4

    def is_valid_date_string(val) -> bool:
        """
        Accept both ISO-like dates and common Excel-style dates such as
        '12/1/2010  2:32:00 PM'.
        """
        if pd.isnull(val):
            return True
        s = str(val).strip()
        if not s:
            return False
        # Normalise internal whitespace so '  ' becomes ' '
        s_norm = " ".join(s.split())

        # Try a small set of explicit formats.
        formats = [
            "%Y-%m-%d",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%m/%d/%Y %I:%M:%S %p",  # e.g. 12/1/2010 2:32:00 PM
            "%m/%d/%Y %H:%M",        # e.g. 12/1/2010 14:32
        ]
        for fmt in formats:
            try:
                pd.to_datetime(s_norm, format=fmt)
                return True
            except ValueError:
                continue
        return False

    date_format_issue_indices = set()
    for col in df.columns:
        if not looks_like_date_col(df[col]):
            continue
        for idx, val in df[col].items():
            if pd.isnull(val):
                continue
            if not is_valid_date_string(val):
                date_format_issue_indices.add(idx)


    # ── Aggregate Failed / Succeeded ──────────────────────────────────
    failed_row_indices = (
        wrong_dtype_row_indices |
        date_format_issue_indices |
        duplicate_row_indices |
        empty_row_indices
    )
    succeeded_count = processed_rows - len(failed_row_indices)


    metadata = {
        "missing_headers_count":    missing_headers_count,
        "unexpected_columns_count": unexpected_columns_count,
        "wrong_datatype_rows":      len(wrong_dtype_row_indices),
        "date_format_issue_rows":   len(date_format_issue_indices),
        "empty_rows":               len(empty_row_indices),
        "duplicate_rows":           len(duplicate_row_indices),
        "processed_rows":           processed_rows,
        "succeeded_rows":           max(succeeded_count, 0),
        "failed_rows":              len(failed_row_indices),
    }

    return JSONResponse(content=metadata)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)