# ShelfSpace

ShelfSpace is an independent, lightweight library lending management system written in Python. Built following clean architecture, domain-driven design principles, and strict separation of concerns, it provides a solid foundation for tracking library inventory, managing physical copies, and executing lending workflows.

---

## 1. Project Overview

ShelfSpace manages the core lifecycle of a library lending desk: tracking cataloged books, physical inventory copies, patron loan records, and availability states. The system is designed to be maintainable, easily testable, and cleanly decoupled so that data storage and user interfaces can evolve independently of business rules.

---

## 2. Problem Statement

Libraries face operational challenges when tracking multiple physical copies of the same book title. Systems that conflate the bibliographic metadata of a book with its physical inventory copies struggle to handle simultaneous loans, track individual item condition/status, or prevent loan collisions. ShelfSpace addresses this by cleanly separating titles from inventory copies, enforcing single-active-loan invariants, and providing transactional rollback safeguards during lending state changes.

---

## 3. Key Features

- **Bibliographic & Inventory Decoupling**: Multiple physical copies (`Copy`) can reference a single catalog title (`Book`) while maintaining independent availability states.
- **Controlled Checkout Operations**: Automatically selects available physical copies, checks for unresolved active loans, sets 14-day due dates, and marks copies as borrowed.
- **Safe State Rollbacks**: Protects checkout and return operations with in-memory state restoration so that persistence errors never leave records in a corrupt or inconsistent state.
- **Collision Protection**: Prevents multiple active loans from being issued against the same physical copy.
- **Repeat Loan Support**: Enables the full lending lifecycle over time, allowing returned copies to be borrowed again without false-positive collision flags.
- **Dependency Injection**: Storage repositories, ID generators, and date providers are fully injectable for deterministic, hermetic testing.
- **Exhaustive Automated Testing**: Comprehensive unit test suite with 100% pass rate across domain models, repositories, and service logic.

---

## 4. Technical Stack

- **Language**: Python 3.10+ (tested on Python 3.14)
- **Data Modeling**: Python Standard Library `dataclasses`
- **Typing**: Python `typing` system (PEP 484 / PEP 585)
- **Testing Framework**: `pytest >= 8.0.0`
- **External Dependencies**: Zero runtime production dependencies (uses Python Standard Library exclusively)

---

## 5. Project Architecture

ShelfSpace follows a layered clean architecture with clear unidirectional boundaries:

```text
┌─────────────────────────────────────────────────────────────┐
│                       Service Layer                         │
│                    (library_service.py)                     │
│    Orchestrates business logic, date calculations, loan     │
│    ID generation, collision checks, and state rollbacks.     │
└──────────────────────────────┬──────────────────────────────┘
                               │
               Uses public repository interfaces
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                      Repository Layer                       │
│                         (store.py)                          │
│    In-memory storage abstractions (BookRepository,          │
│    CopyRepository, LoanRepository). Encapsulates internal   │
│    hash maps and prevents accidental record overwrites.     │
└──────────────────────────────┬──────────────────────────────┘
                               │
                Stores and retrieves domain objects
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                        Domain Layer                         │
│                         (models.py)                         │
│    Pure data structures (Book, Copy, Loan) using            │
│    dataclasses. Free from business or persistence logic.    │
└─────────────────────────────────────────────────────────────┘
```

### Layer Communication Guidelines
- **Domain Models (`models.py`)** are pure entity dataclasses with zero external dependencies. They contain no database or service logic.
- **Repositories (`store.py`)** manage entity collections keyed by unique identifiers (`isbn`, `copy_id`, `loan_id`). They provide `add`, `get`, `list_all`, and `update` methods. Repositories do not make lending business decisions.
- **Service Layer (`library_service.py`)** coordinates repositories through public methods only. It enforces all lending policies, validates inputs, and ensures state consistency.
- **Tests (`tests/`)** verify each layer in isolation as well as integrated workflows through public APIs.

---

## 6. Project Directory Structure

```text
ShelfSpace/
├── .venv/                      # Isolated Python virtual environment (ignored by git)
├── tests/                      # Automated test suite
│   ├── __init__.py             # Test package marker
│   ├── test_library_service.py # Tests for business logic and lending workflows
│   ├── test_models.py          # Tests for domain entity dataclasses
│   └── test_store.py           # Tests for in-memory repository operations
├── .gitignore                  # Git ignore rules for Python, virtualenvs, and test caches
├── library_service.py          # Service layer enforcing library lending business rules
├── models.py                   # Pure domain models (Book, Copy, Loan)
├── pytest.ini                  # Pytest configuration and pythonpath discovery
├── README.md                   # Comprehensive project documentation
├── requirements.txt            # Test dependency specification (pytest)
└── store.py                    # In-memory repository abstractions
```

---

## 7. Domain Models

All domain entities are defined in `models.py` as Python dataclasses:

### `Book`
Represents the bibliographic entity in the library catalog:
- `title` (`str`): Title of the book.
- `author` (`str`): Author(s) of the book.
- `isbn` (`str`): Unique International Standard Book Number.

### `Copy`
Represents a physical, inventory-tracked item on the shelf:
- `copy_id` (`str`): Unique asset identifier (e.g., barcode).
- `book` (`Book`): Direct reference to the associated `Book` entity.
- `is_available` (`bool`, default: `True`): Availability status for borrowing.

### `Loan`
Represents a lending transaction record:
- `loan_id` (`str`): Unique transaction identifier.
- `copy` (`Copy`): Direct reference to the borrowed `Copy`.
- `borrower_name` (`str`): Name of the borrower.
- `due_date` (`datetime.date`): Date the item is due back.
- `returned` (`bool`, default: `False`): Status indicating if the loan has been closed.

---

## 8. Repository Responsibilities

Defined in `store.py`, repositories isolate storage details behind clean public interfaces:

| Repository | Primary Key | Methods | Responsibilities |
|---|---|---|---|
| `BookRepository` | `isbn` (`str`) | `add`, `get`, `list_all` | Stores catalog entries; raises `DuplicateRecordError` on key collision. |
| `CopyRepository` | `copy_id` (`str`) | `add`, `get`, `get_by_isbn`, `list_all`, `update` | Manages physical items; supports multiple copies per ISBN; raises `RecordNotFoundError` on invalid update. |
| `LoanRepository` | `loan_id` (`str`) | `add`, `get`, `list_all`, `update` | Stores lending records; provides lookup and update operations; prevents duplicate IDs. |

All internal dictionaries (`_books`, `_copies`, `_loans`) are private and cannot be mutated directly by external layers.

---

## 9. Checkout and Return Workflows

### Checkout Workflow (`LibraryService.checkout`)
1. **Validate Inputs**: Ensures `isbn` and `borrower_name` are non-empty strings.
2. **Locate Catalog Book**: Retrieves the book via `BookRepository.get(isbn)`. If absent, raises `BookNotFoundError`.
3. **Locate Available Copy**: Retrieves all copies for the ISBN via `CopyRepository.get_by_isbn(isbn)` and selects the first with `is_available == True`. If none, raises `NoCopyAvailableError`.
4. **Collision Check**: Verifies that the selected copy has no active, unreturned loan in `LoanRepository`.
5. **Compute Due Date**: Calculates due date as 14 days from either `checkout_date` or the injected `date_provider`.
6. **Pre-Validate Loan ID**: Generates a loan ID and verifies it does not already exist in `LoanRepository` (raising `DuplicateLoanIdError` if collided).
7. **Protected Persistence Sequence**:
   - Saves original copy availability state.
   - Marks `available_copy.is_available = False`.
   - Persists copy update to `CopyRepository`.
   - Persists new `Loan` to `LoanRepository`.
   - If persistence fails, automatically restores in-memory availability and rolls back the repository write.

### Return Workflow (`LibraryService.return_copy`)
1. **Validate Input**: Ensures `loan_id` is a non-empty string.
2. **Locate Loan**: Queries `LoanRepository.get(loan_id)`. If absent, raises `LoanNotFoundError`.
3. **Verify State**: Checks if `loan.returned` is already `True`. If so, raises `LoanAlreadyReturnedError`.
4. **Protected Return Sequence**:
   - Captures original loan and copy states.
   - Marks `loan.returned = True`.
   - Persists loan update to `LoanRepository`.
   - Marks `loan.copy.is_available = True`.
   - Persists copy update to `CopyRepository`.
   - If copy update fails, restores loan and copy states and rolls back `LoanRepository`.

---

## 10. Exception Handling

ShelfSpace implements an explicit, structured exception hierarchy:

```text
Exception
├── DuplicateRecordError        # store.py: Raised on duplicate entity ID add
├── RecordNotFoundError          # store.py: Raised when updating non-existent entity
└── LibraryServiceError         # library_service.py: Base domain service error
    ├── BookNotFoundError       # Catalog book not found for given ISBN
    ├── NoCopyAvailableError    # No physical copies available for checkout
    ├── DuplicateLoanIdError    # Generated or provided loan ID already exists
    ├── LoanNotFoundError       # Loan record does not exist
    ├── LoanAlreadyReturnedError# Loan has already been settled and closed
    └── RollbackError           # Raised when an abort/rollback operation fails
```

- Standard input validation failures raise Python's built-in `ValueError`.
- `RollbackError` preserves the triggering failure via Python's exception chaining (`from original_exc`).

---

## 11. Installation Instructions

### Prerequisites
- Python 3.10 or higher installed on your system.

### Clone or Open the Project
Open a terminal in the project root directory (`ShelfSpace`).

---

## 12. Virtual Environment Setup

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

*(If script execution is disabled on PowerShell, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser` first.)*

### Windows (Command Prompt)
```cmd
python -m venv .venv
.\.venv\Scripts\activate.bat
```

### Linux / macOS
```bash
python3 -m venv .venv
source .venv/bin/activate
```

---

## 13. Dependency Installation

With the virtual environment activated, install the test dependencies:

```powershell
pip install -r requirements.txt
```

---

## 14. How to Run the Test Suite

Execute `pytest` directly using the virtual environment:

### Windows PowerShell
```powershell
.\.venv\Scripts\python -m pytest -v
```

### Activated Environment
```bash
pytest -v
```

---

## 15. Example Usage of `LibraryService`

```python
from datetime import date
from library_service import LibraryService
from models import Book, Copy
from store import BookRepository, CopyRepository, LoanRepository

# 1. Initialize repositories and service
book_repo = BookRepository()
copy_repo = CopyRepository()
loan_repo = LoanRepository()

service = LibraryService(
    book_repo=book_repo,
    copy_repo=copy_repo,
    loan_repo=loan_repo,
    date_provider=lambda: date(2026, 11, 21),
)

# 2. Add book to catalog
book = Book(
    title="Clean Architecture",
    author="Robert C. Martin",
    isbn="978-0134494166",
)
book_repo.add(book)

# 3. Add two physical copies of the same book
copy1 = Copy(copy_id="COPY-001", book=book)
copy2 = Copy(copy_id="COPY-002", book=book)
copy_repo.add(copy1)
copy_repo.add(copy2)

# 4. Check out the first copy
loan1 = service.checkout(isbn="978-0134494166", borrower_name="Alice")
print(f"Loan 1 ID: {loan1.loan_id}, Copy: {loan1.copy.copy_id}, Due: {loan1.due_date}")

# 5. Check out the second copy independently
loan2 = service.checkout(isbn="978-0134494166", borrower_name="Bob")
print(f"Loan 2 ID: {loan2.loan_id}, Copy: {loan2.copy.copy_id}, Due: {loan2.due_date}")

# 6. Return the first copy
returned_loan1 = service.return_copy(loan_id=loan1.loan_id)
print(f"Loan 1 Closed: {returned_loan1.returned}, Copy 1 Available: {copy1.is_available}")

# Copy 2 remains checked out
print(f"Copy 2 Available: {copy2.is_available}")  # False
```

---

## 16. Current Limitations and Future Improvements

### Current Limitations
- **In-Memory Storage**: Data is stored in memory dictionaries and does not persist across application restarts.
- **Single-Process Environment**: Repository operations are synchronous and designed for single-process memory.
- **Catalog Management**: Adding books and registering inventory copies is currently performed via repositories rather than dedicated catalog service endpoints.

### Future Improvements
1. **Persistent Storage Layer**: Implement database-backed repository adapters (e.g. SQLite, PostgreSQL via SQLAlchemy) implementing the same repository interfaces.
2. **Catalog Service**: Introduce high-level service methods for cataloging new titles and barcoding incoming physical copies.
3. **Borrower Limits & Fines**: Support patron borrow limits, overdue policies, renewal logic, and fee calculations.
4. **Application Interface**: Expose service functionality via a CLI or REST API (e.g. FastAPI) once business rules mature.
