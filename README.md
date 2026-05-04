# ETL Data Cleaning API

A production-ready **FastAPI** service for automated and manual data quality analysis and cleaning of CSV/Excel files. Supports two-step human-in-the-loop workflows as well as fully automated null-drop pipelines — with rich metadata reporting on data issues.

---

## Features

- **Auto Mode** — Drop all rows with NULL values in one shot, get a clean CSV back instantly
- **Manual Mode** — Inspect problematic rows first, decide which to drop, then clean
- **Metadata Analysis** — Full data quality report per upload: missing headers, duplicate rows, wrong datatypes, date format issues, empty rows
- **Row Inspection** — Fetch any specific row(s) by index before deciding to drop
- **Multi-format Support** — Handles `.csv`, `.xlsx` (calamine engine), `.xls` (xlrd engine)
- **JSON-safe Responses** — All `NaN`, `Inf`, `-Inf` values safely handled in API responses

---

## Tech Stack

| Layer | Technology |
|---|---|
| API Framework | FastAPI + Uvicorn |
| Data Processing | Pandas + NumPy |
| Excel Parsing | python-calamine (xlsx), xlrd (xls) |
| Response Format | JSON + CSV (FileResponse) |

---

## Project Structure

```
etl-data-cleaning-api/
│
├── main.py                 # All FastAPI endpoints and ETL logic
├── sample_data/            # Place sample CSV/XLSX files here for testing
├── requirements.txt        # Python dependencies
├── Dockerfile              # Docker support
├── .gitignore
├── LICENSE
└── README.md
```

---

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/SyedWasifAli2136/etl-data-cleaning-api.git
cd etl-data-cleaning-api
```

### 2. Create a virtual environment

```bash
python -m venv venv
source venv/bin/activate        # On Windows: venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the server

```bash
cd src
uvicorn main:app --reload
```

API live at: `http://localhost:8000`  
Interactive docs: `http://localhost:8000/docs`

---

## API Endpoints

### `POST /etl/check`
First step — check data or auto-clean it.

| Parameter | Type | Description |
|---|---|---|
| `file` | File | CSV, XLS, or XLSX upload |
| `mode` | string | `"auto"` or `"manual"` |

**Auto mode** → drops all NULL rows, returns clean `processed_data.csv`

**Manual mode** → returns indices of rows that contain NULLs:
```json
{
  "rows_with_null": [2, 5, 11, 14],
  "total_rows": 4
}
```

---

### `POST /etl/get_row`
Fetch specific rows by index to inspect before dropping.

| Parameter | Type | Description |
|---|---|---|
| `file` | File | Same file as step 1 |
| `indices` | string | Comma-separated row indices e.g. `"2,5,11"` |

**Response:**
```json
{
  "rows": [
    {"name": "John", "age": null, "email": "john@example.com"},
    {"name": null, "age": 30, "email": "jane@example.com"}
  ]
}
```

---

### `POST /etl/drop_indices`
Drop specific rows by index and get a clean CSV back.

| Parameter | Type | Description |
|---|---|---|
| `file` | File | Same file as step 1 |
| `indices` | string | Comma-separated row indices to drop e.g. `"2,5"` |

**Response:** Downloads `processed_data.csv` with the specified rows removed.

---

### `POST /etl/metadata`
Full data quality report for any uploaded file.

| Parameter | Type | Description |
|---|---|---|
| `file` | File | CSV, XLS, or XLSX upload |

**Response:**
```json
{
  "missing_headers_count": 1,
  "unexpected_columns_count": 0,
  "wrong_datatype_rows": 3,
  "date_format_issue_rows": 2,
  "empty_rows": 4,
  "duplicate_rows": 1,
  "processed_rows": 150,
  "succeeded_rows": 139,
  "failed_rows": 11
}
```

---

## Two-Step Manual Workflow

```
Upload file + mode="manual"
        │
        ▼
  /etl/check  ──▶  Returns: rows_with_null indices
        │
        ▼
  /etl/get_row  ──▶  Inspect specific rows (optional)
        │
        ▼
  /etl/drop_indices  ──▶  Drop chosen rows → clean CSV
```

## Auto Workflow

```
Upload file + mode="auto"
        │
        ▼
  /etl/check  ──▶  Drops all NULL rows → clean CSV instantly
```

---

## Metadata Detection Logic

| Issue | Detection Method |
|---|---|
| Missing headers | Unnamed or blank column names |
| Empty rows | Rows where all values are NULL |
| Duplicate rows | `pandas.DataFrame.duplicated()` |
| Wrong datatypes | Dominant-type inference per column |
| Date format issues | Heuristic: ≥40% parseable as dates, then flags non-conforming rows |

---

## Docker

```bash
docker build -t etl-api .
docker run -p 8000:8000 etl-api
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

*Built by [Syed Wasif Ali](https://github.com/SyedWasifAli2136) · AI Engineer*