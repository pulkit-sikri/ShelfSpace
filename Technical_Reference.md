# ShelfSpace — Technical Reference

ShelfSpace is a lightweight library lending management system written in Python. Built with clean architecture and strict separation of concerns, it separates domain models, in-memory repositories, service-layer business rules, and the FastAPI HTTP interface.

---

## 1. Project Overview

ShelfSpace manages cataloged books, individual physical inventory copies, patron loan records, lending workflows (checkout, return, overdue tracking), and relevance-ranked catalog search. All business rules remain independent of both storage and HTTP transport.

---

## 2. Project Architecture

```text
┌─────────────────────────────────────────────────────────────┐
│                         API Layer                           │
│                          (api/)                             │
│    FastAPI app factory, routes, Pydantic schemas,           │
│    dependency injection, and exception-to-HTTP mapping.     │
└──────────────────────────────┬──────────────────────────────┘
                               │
                 Calls public service methods
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                       Service Layer                         │
│                    (library_service.py)                     │
│    Lending rules, date calculations, collision checks,      │
│    rollback safeguards, and relevance-ranked search.        │
└──────────────────────────────┬──────────────────────────────┘
                               │
               Uses public repository interfaces
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                      Repository Layer                       │
│                         (store.py)                          │
│    In-memory repositories (BookRepository, CopyRepository,  │
│    LoanRepository) encapsulating private entity maps.       │
└──────────────────────────────┬──────────────────────────────┘
                               │
                Stores and retrieves domain objects
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                        Domain Layer                         │
│                         (models.py)                         │
│    Pure dataclasses (Book, Copy, Loan).                     │
└─────────────────────────────────────────────────────────────┘
```

### Directory Structure

```text
ShelfSpace/
├── api/
│   ├── __init__.py             # Exports create_app and app
│   ├── dependencies.py         # FastAPI dependency provider (get_library_service)
│   ├── main.py                 # create_app() factory, exception handlers, module app
│   ├── routes.py               # REST endpoint definitions
│   └── schemas.py              # Pydantic v2 request/response schemas
├── data/
│   ├── __init__.py             # Seed package marker
│   └── seed.py                 # Deterministic, idempotent catalog seeding (24 books, 34 copies)
├── tests/
│   ├── __init__.py
│   ├── test_models.py          # Domain model unit tests
│   ├── test_store.py           # Repository unit tests
│   ├── test_library_service.py # Service unit tests (lending + search + queries)
│   └── api/
│       ├── __init__.py
│       └── test_endpoints.py   # Isolated FastAPI TestClient integration tests
├── .gitignore
├── library_service.py
├── models.py
├── pytest.ini
├── README.md
├── requirements.txt
├── store.py
├── Technical_Reference.md
└── WEEK_2_TASKS.md
```

---

## 3. Technical Stack

- **Language:** Python 3.10+ (tested on Python 3.14.4)
- **Web Framework:** `fastapi >= 0.165.0`, `uvicorn >= 0.55.0`
- **Schemas & Validation:** `pydantic >= 2.9.0`
- **Testing:** `pytest >= 8.0.0`, `httpx2 >= 2.18.0` (for `fastapi.testclient.TestClient`)

---

## 4. Domain Models & Repositories

### Domain Models (`models.py`)
- **`Book(title: str, author: str, isbn: str)`**: Bibliographic catalog entry.
- **`Copy(copy_id: str, book: Book, is_available: bool = True)`**: Physical inventory item.
- **`Loan(loan_id: str, copy: Copy, borrower_name: str, due_date: date, returned: bool = False)`**: Lending transaction record.

### Repositories (`store.py`)
- **`BookRepository`**: Keyed by `isbn` (`add`, `get`, `list_all`).
- **`CopyRepository`**: Keyed by `copy_id` (`add`, `get`, `get_by_isbn`, `list_all`, `update`).
- **`LoanRepository`**: Keyed by `loan_id` (`add`, `get`, `list_all`, `update`).

All internal dictionaries (`_books`, `_copies`, `_loans`) remain private; neither routes nor tests bypass public methods.

---

## 5. Service Layer (`library_service.py`)

### Lending & Query Methods
- `checkout(isbn, borrower_name, checkout_date=None) -> Loan`
- `return_copy(loan_id) -> Loan`
- `list_overdue(today) -> list[Loan]`
- `list_books() -> list[Book]`
- `get_loan(loan_id) -> Loan` (validates non-empty string, raises `LoanNotFoundError` if absent)
- `search_books(query) -> list[Book]`

### Search Scoring Algorithm (`LibraryService.search_books`)
1. **Input Validation & Normalization:** Rejects non-strings, empty strings, and whitespace-only strings with `ValueError`. Normalizes whitespace via `" ".join(query.split()).lower()`.
2. **Additive Case-Insensitive Scoring:**
   - `+10` if `book.title.lower() == normalized_query` (exact title match)
   - `+5` if `normalized_query in book.title.lower()` (title contains query)
   - `+3` if `normalized_query in book.author.lower()` (author contains query)
3. **Filtering:** Books with a total score of `0` are excluded.
4. **Sorting & Tie-Breaking:** Uses Python's `sorted()` with custom key `lambda item: (-item[0], item[1].title.lower(), item[1].isbn)` — primary sort by descending score, secondary deterministic sort by alphabetical title (and ISBN if titles match).
5. **Result Cap:** Returns at most the top `10` matching `Book` objects.

---

## 6. API Layer (`api/`)

### Application Initialization & Dependency Injection
- `create_app(service: Optional[LibraryService] = None, seed: bool = True) -> FastAPI` in `api/main.py` creates an isolated `FastAPI` instance with `app.state.library_service`.
- When `service` is omitted, `_build_default_service(seed=seed)` creates fresh `BookRepository`, `CopyRepository`, and `LoanRepository` instances and optionally runs `seed_library()`.
- `get_library_service(request: Request) -> LibraryService` in `api/dependencies.py` injects `request.app.state.library_service` into route handlers.
- Module-level `app = create_app()` is exposed for Uvicorn (`uvicorn api.main:app --reload`).

### Pydantic Schemas (`api/schemas.py`)
- `CheckoutRequest`: `isbn`, `borrower_name` (validated non-empty and non-whitespace).
- `BookResponse`: `title`, `author`, `isbn` with `from_domain(book)`.
- `LoanResponse`: `loan_id`, `copy_id`, `book: BookResponse`, `borrower_name`, `due_date`, `returned` with `from_domain(loan)`.
- `CheckoutResponse(LoanResponse)`: Returned on `POST /checkout` (`201`).
- `ReturnResponse(LoanResponse)`: Adds `message` field with `from_loan(loan)`.
- `SearchResponse`: `query`, `count`, `results: list[BookResponse]`.
- `PaginatedBooksResponse`: `items: list[BookResponse]`, `page`, `page_size`, `total`, `total_pages`.
- `ErrorResponse`: `detail: str`.

### Endpoints (`api/routes.py`)
- `POST /checkout` -> `201 Created` (`CheckoutResponse`)
- `POST /return/{loan_id}` -> `200 OK` (`ReturnResponse`)
- `GET /books/search?q=<query>` -> `200 OK` (`SearchResponse`) — registered before any dynamic `/books/...` routes
- `GET /books?page=1&page_size=10` -> `200 OK` (`PaginatedBooksResponse`)
- `GET /loans/{loan_id}` -> `200 OK` (`LoanResponse`)

### Pagination Calculations
- Query constraints: `page >= 1` (default `1`), `1 <= page_size <= 100` (default `10`).
- `total = len(all_books)`
- `total_pages = math.ceil(total / page_size) if total > 0 else 0`
- Slice: `start = (page - 1) * page_size`, `end = start + page_size`, `items = all_books[start:end]`.
- Empty catalog returns `items=[]`, `total=0`, `total_pages=0`. Out-of-range pages return `items=[]` with accurate `total` and `total_pages`.

### Exception-to-HTTP Mapping (`api/main.py`)
| Service / Validation Exception | HTTP Status |
|---|---|
| `NoCopyAvailableError` | `409 Conflict` |
| `LoanAlreadyReturnedError` | `409 Conflict` |
| `DuplicateLoanIdError` | `409 Conflict` |
| `BookNotFoundError` | `404 Not Found` |
| `LoanNotFoundError` | `404 Not Found` |
| `ValueError` | `422 Unprocessable Entity` |

---

## 7. Seed Data (`data/seed.py`)

`SEED_CATALOG` defines **24 varied books** across programming, software engineering, computer science, fiction, and non-fiction, with overlapping terms (`Python`, `Clean`, `Design`, `Data`, `Systems`, `Algorithms`, `Martin`) to demonstrate search ranking. It creates **34 physical copies** (33 available across 23 books, and 1 unavailable copy for *"The Art of Computer Programming"* to support deterministic `409 Conflict` checkout testing). `seed_library(book_repo, copy_repo)` checks existing ISBNs and `copy_id`s before adding, making it idempotent and safe to repeat.

---

## 8. Test Architecture & Verification

- **Unit & Service Tests (`tests/test_models.py`, `tests/test_store.py`, `tests/test_library_service.py`):** 108 tests (88 Week 1 + 20 Week 2 service tests).
- **Cache Tests (`tests/cache/test_lru_cache.py`):** 9 unit and instrumented service-cache tests.
- **SQLite Persistence & Concurrency Tests (`tests/database/test_sqlite_persistence.py`):** 7 integration tests using temporary SQLite database files.
- **API Integration Tests (`tests/api/test_endpoints.py`):** 39 tests using `FastAPI` `TestClient` (including `/stats`, `/overview`, `/loans`, `/books/{isbn}`, and static frontend serving).
- **Run Commands:**
  - `.\.venv\Scripts\python.exe -m pytest -v` (163 passed)
  - `.\.venv\Scripts\python.exe -m pytest -W error` (163 passed, 0 warnings)

---

## 9. Known Limitations & Future Extension Points

### Known Limitations
- **Single-Node SQLite:** Default persistence uses local SQLite (`shelfspace.db`) with `BEGIN IMMEDIATE` locking, suited for single-node deployments.
- **No Authentication:** Endpoints are open without user accounts or authorization.
- **Copy Availability Not in `BookResponse`:** `GET /books` and `GET /books/search` return bibliographic metadata (`title`, `author`, `isbn`) without per-book copy counts.

### Future Extension Points
- **Client-Server SQL:** Swap `SqliteDatabase` for PostgreSQL/SQLAlchemy repositories using the same repository contracts.
- **Catalog Management Endpoints:** Add `POST /books` and `POST /copies` routes.
- **Authentication & Rate Limiting:** Add FastAPI middleware/dependencies without altering `LibraryService` core rules.
