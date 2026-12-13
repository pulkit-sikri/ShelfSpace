# ShelfSpace

### Library Lending System — SQLite Persistence, LRU Caching & Web Interface

ShelfSpace is a Python-based library lending management system built with a clean, layered architecture. It manages books, physical copies, borrowing workflows, relevance-ranked catalog search, SQLite persistence, and a same-origin web interface while keeping business logic decoupled from HTTP and storage details.

---

## Features

- **Domain & Layered Architecture:** `Book`, `Copy`, and `Loan` dataclasses orchestrated by `LibraryService` (`checkout`, `return_copy`, `list_overdue`, `search_books`, `list_books`, `get_loan`).
- **SQLite Persistence (Default):** Built-in `sqlite3` storage (`SqliteBookRepository`, `SqliteCopyRepository`, `SqliteLoanRepository`) with `PRAGMA foreign_keys = ON` and automatic schema initialization + idempotent seeding.
- **Configurable Storage Switching:** Switch cleanly between `sqlite` (default) and `memory` via `SHELFSPACE_STORAGE` without modifying `LibraryService`.
- **Thread-Safe LRU Search Cache:** `collections.OrderedDict`-backed `LRUCache` keyed by normalized search query, automatically invalidated on successful checkout or return.
- **Concurrency-Safe Checkout:** SQLite `BEGIN IMMEDIATE` transactions protect the availability-check-to-loan-creation sequence against simultaneous checkout races.
- **FastAPI REST API & `/stats`:** Clean endpoints with Pydantic v2 schemas, HTTP exception mapping, OpenAPI docs, and live cache telemetry at `GET /stats`.
- **Same-Origin Web Frontend:** Vanilla HTML5/CSS3/JS interface served directly by FastAPI at `/` with Dashboard, Cache Analytics, Paginated Catalogue, Search, Checkout, and Return workflows.

---

## Technology Stack

- **Language:** Python 3.10+ (verified on Python 3.14)
- **Backend & Validation:** FastAPI, Uvicorn, Pydantic v2
- **Persistence:** Python `sqlite3` (plus in-memory repositories for unit tests)
- **Caching:** Thread-safe `collections.OrderedDict` LRU cache
- **Frontend:** HTML5, CSS3, Vanilla JavaScript, Fetch API
- **Testing:** Pytest + FastAPI `TestClient` (`httpx2`)

---

## Architecture & Project Structure

```text
API Layer (api/)                   -> FastAPI app factory, routes, Pydantic schemas, HTTP error mapping
Service Layer (library_service.py) -> Lending rules, search scoring, LRU caching, transaction scoping
Persistence Layer (database/, store.py) -> SQLite & in-memory repositories implementing shared contracts
Domain Layer (models.py)           -> Pure dataclasses (Book, Copy, Loan)
```

```text
ShelfSpace/
├── api/                    # FastAPI app factory, routes, schemas, dependencies
├── cache/                  # Thread-safe LRUCache implementation
├── data/                   # Deterministic seed catalog (24 books, 34 copies)
├── database/               # SQLite schema, connection/transaction manager, repositories
├── frontend/               # Same-origin SPA (index.html, style.css, app.js)
├── tests/                  # Unit, cache, SQLite persistence/concurrency, and API tests
├── library_service.py      # Business rules, search scoring, cache integration
├── models.py               # Domain dataclasses
├── store.py                # In-memory repositories & shared repository exceptions
├── requirements.txt        # Project dependencies
├── pytest.ini              # Pytest configuration
├── README.md               # Public project documentation
└── Technical_Reference.md  # Detailed technical architecture reference
```

---

## SQLite Persistence, Caching & Concurrency

- **Database Configuration:**
  - `SHELFSPACE_STORAGE`: `sqlite` (default) or `memory`.
  - `SHELFSPACE_DB_PATH`: Path to the SQLite file (defaults to `shelfspace.db` in the project root).
  - Schema creation and idempotent catalog seeding run automatically at app creation/startup.
- **LRU Caching & Invalidation:**
  - `LibraryService.search_books(query)` normalizes whitespace and case (`" ".join(query.split()).lower()`), checks `LRUCache` (default capacity `100`), and returns defensive `Book` copies on hit.
  - Successful `checkout()` and `return_copy()` calls invalidate cached search entries while preserving cumulative hit/miss counters; failed operations do not invalidate the cache.
- **Concurrency Protection:**
  - `SqliteDatabase.transaction(immediate=True)` wraps `checkout()` and `return_copy()` in a `BEGIN IMMEDIATE` transaction so concurrent requests for the last copy serialize at the database write reservation, guaranteeing at most one winner.

---

## API Endpoints

| Method | Endpoint | Purpose | Status Codes |
|---|---|---|---|
| `POST` | `/checkout` | Check out an available physical copy | `201`, `404`, `409`, `422` |
| `POST` | `/return/{loan_id}` | Return a borrowed copy | `200`, `404`, `409`, `422` |
| `GET` | `/books` | List catalog books (paginated) | `200`, `422` |
| `GET` | `/books/search?q=<query>` | Relevance-ranked book search (top 10) | `200`, `422` |
| `GET` | `/loans/{loan_id}` | Retrieve loan details by ID | `200`, `404`, `422` |
| `GET` | `/stats` | Retrieve LRU search cache statistics | `200` |

### Search Scoring & Pagination

- **Search Scoring:** Case-insensitive, additive: `+10` exact title match, `+5` title contains query, `+3` author contains query. Zero-score books are excluded; results sort by descending score with alphabetical title tie-breaking, capped at **10** books.
- **Pagination:** `GET /books` defaults to `page=1` (`>= 1`) and `page_size=10` (`1..100`), returning `items`, `page`, `page_size`, `total`, and `total_pages`.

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

### 2. Start the Application

```powershell
# Default (SQLite persistence at ./shelfspace.db)
python -m uvicorn api.main:app --reload

# Optional: run with in-memory storage
$env:SHELFSPACE_STORAGE="memory"; python -m uvicorn api.main:app --reload
```

- **Web Frontend:** `http://127.0.0.1:8000/`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **OpenAPI JSON:** `http://127.0.0.1:8000/openapi.json`

### 3. Run All Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pytest -W error
```

Current test suite: **163 passed** across unit, cache, SQLite persistence/concurrency, and API integration tests (**0 warnings**).
