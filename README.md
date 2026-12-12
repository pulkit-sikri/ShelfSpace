# ShelfSpace

### Library Lending System & FastAPI REST Service (Week 2)

ShelfSpace is a Python-based library lending management system built with a clean, layered architecture. It manages books, physical copies, borrowing workflows, and relevance-ranked catalog search while keeping business logic decoupled from HTTP and storage concerns.

---

## Main Features

- **Domain & In-Memory Storage (Week 1):** `Book`, `Copy`, and `Loan` dataclasses backed by encapsulated in-memory repositories (`BookRepository`, `CopyRepository`, `LoanRepository`).
- **Lending Workflows:** Checkout with 14-day due dates, collision protection, copy returns, overdue tracking (`list_overdue`), and rollback safeguards.
- **FastAPI REST API (Week 2):** Clean HTTP endpoints with Pydantic request/response schemas, dependency injection, and automatic OpenAPI documentation.
- **Relevance-Ranked Search:** Case-insensitive search in `LibraryService.search_books(query)` with additive scoring (+10 exact title, +5 title contains, +3 author contains), alphabetical tie-breaking, and a top-10 cap.
- **Paginated Catalog Listing:** `GET /books` with configurable `page` and `page_size` parameters and pagination metadata.
- **Deterministic Seed Data:** 24 varied books and 34 physical copies seeded idempotently via `data/seed.py`.
- **Web Frontend:** Single-page HTML/CSS/JS interface served directly by FastAPI on the same origin.
- **Automated Testing:** 143 passing tests across unit, service, and isolated API integration suites.

---

## Technology Stack

- **Language:** Python 3.10+ (verified on Python 3.14)
- **Backend & Validation:** FastAPI, Uvicorn, Pydantic v2
- **Frontend:** HTML5, CSS3, Vanilla JavaScript, Fetch API
- **Testing:** Pytest + FastAPI `TestClient` (`httpx2`)

---

## Project Structure

```text
ShelfSpace/
├── api/                    # FastAPI app factory, routes, schemas, dependencies
├── data/                   # Deterministic seed catalog (24 books, 34 copies)
├── frontend/               # Same-origin SPA (index.html, style.css, app.js)
├── tests/                  # Unit, service, and isolated API integration tests
├── models.py               # Domain dataclasses (Book, Copy, Loan)
├── store.py                # Encapsulated in-memory repositories
├── library_service.py      # Business rules, lending workflows, search scoring
├── requirements.txt        # Project dependencies
├── pytest.ini              # Pytest configuration
├── README.md               # Public project documentation
└── Technical_Reference.md  # Detailed technical architecture reference
```

---

## Architecture Overview

```text
API Layer (api/)            -> HTTP routing, Pydantic schemas, dependency injection, HTTP error mapping
Service Layer (library_service.py) -> Lending rules, search scoring & ranking, overdue queries
Repository Layer (store.py) -> Encapsulated in-memory storage (Book, Copy, Loan)
Domain Layer (models.py)    -> Pure dataclasses (Book, Copy, Loan)
```

---

## API Endpoints

| Method | Endpoint | Purpose | Status Codes |
|---|---|---|---|
| `POST` | `/checkout` | Check out an available physical copy | `201`, `404`, `409`, `422` |
| `POST` | `/return/{loan_id}` | Return a borrowed copy | `200`, `404`, `409`, `422` |
| `GET` | `/books` | List catalog books (paginated) | `200`, `422` |
| `GET` | `/books/search?q=<query>` | Relevance-ranked book search (top 10) | `200`, `422` |
| `GET` | `/loans/{loan_id}` | Retrieve loan details by ID | `200`, `404`, `422` |

### Example Requests & Responses

**1. Checkout (`POST /checkout`)**

Request:
```json
{
  "isbn": "9780132350884",
  "borrower_name": "Alex"
}
```

Response (`201 Created`):
```json
{
  "loan_id": "LOAN-A1B2C3D4",
  "copy_id": "COPY-9780132350884-01",
  "book": {
    "title": "Clean Code",
    "author": "Robert C. Martin",
    "isbn": "9780132350884"
  },
  "borrower_name": "Alex",
  "due_date": "2026-12-20",
  "returned": false
}
```

**2. Return (`POST /return/{loan_id}`)**

Response (`200 OK`):
```json
{
  "loan_id": "LOAN-A1B2C3D4",
  "copy_id": "COPY-9780132350884-01",
  "book": {
    "title": "Clean Code",
    "author": "Robert C. Martin",
    "isbn": "9780132350884"
  },
  "borrower_name": "Alex",
  "due_date": "2026-12-20",
  "returned": true,
  "message": "Loan 'LOAN-A1B2C3D4' returned successfully."
}
```

**3. List Books (`GET /books?page=1&page_size=10`)**

Response (`200 OK`):
```json
{
  "items": [
    {
      "title": "Clean Code",
      "author": "Robert C. Martin",
      "isbn": "9780132350884"
    }
  ],
  "page": 1,
  "page_size": 10,
  "total": 24,
  "total_pages": 3
}
```

**4. Search Books (`GET /books/search?q=python`)**

Response (`200 OK`):
```json
{
  "query": "python",
  "count": 4,
  "results": [
    {"title": "Python", "author": "Python Press", "isbn": "9780000000001"},
    {"title": "Fluent Python", "author": "Luciano Ramalho", "isbn": "9781491946008"},
    {"title": "Learning Python", "author": "Mark Lutz", "isbn": "9781449355739"},
    {"title": "Python Programming", "author": "John Zelle", "isbn": "9781590282755"}
  ]
}
```

**5. Retrieve Loan (`GET /loans/{loan_id}`)**

Returns `200 OK` with `LoanResponse`, or `404 Not Found`:
```json
{
  "detail": "Loan with ID 'LOAN-UNKNOWN' not found."
}
```

---

## Search Ranking & Pagination

- **Search Scoring:** Case-insensitive, whitespace-normalized, additive scoring:
  - `+10` points for exact title match
  - `+5` points if title contains query
  - `+3` points if author contains query
  - Results with score `0` are excluded, sorted by descending score with alphabetical title tie-breaking, and capped at **10** books.
- **Pagination:** `GET /books` defaults to `page=1` (`>= 1`) and `page_size=10` (`1..100`). Returns `items`, `page`, `page_size`, `total`, and `total_pages`.

---

## Web Frontend

ShelfSpace includes a same-origin single-page web interface served directly by FastAPI from `frontend/`.

- **Frontend Stack:** HTML5, CSS3, Vanilla JavaScript, and the Fetch API (no frontend frameworks or build tools).
- **Features:** Library Dashboard (live catalog counts and session activity), Paginated Book Catalogue, Relevance-Ranked Search (`GET /books/search` with 300ms debounce), Checkout Form (`POST /checkout`), and Return / Loan Lookup Form (`POST /return/{loan_id}`, `GET /loans/{loan_id}`).
- **Same-Origin Communication:** FastAPI serves `frontend/index.html` at `/` and static assets at `/static`, so the browser communicates directly with the API endpoints without CORS configuration.

### Start and Open in Browser

```powershell
uvicorn api.main:app --reload
```

- **Web Frontend:** `http://127.0.0.1:8000/`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`

---

## Getting Started

### 1. Virtual Environment & Dependencies

**Windows PowerShell:**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Start the FastAPI Server

```powershell
uvicorn api.main:app --reload
```

Open interactive API documentation in your browser:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

### 3. Run All Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pytest -W error
```

Current test suite: **143 passed** (88 Week 1 unit tests + 20 Week 2 service tests + 35 API & static-hosting tests), **0 warnings**.

---

## Current Scope

ShelfSpace implements the Week 1 lending core, Week 2 FastAPI REST API (with relevance-ranked search, deterministic seed data, and pagination), and a same-origin web frontend. Persistent database storage, authentication, caching, and deployment infrastructure remain outside the current scope.
