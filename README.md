# ShelfSpace

### Week 1 — Core Data Model & In-Memory Library Lending System

ShelfSpace is a Python-based library lending management system designed with a clean, layered architecture. It manages books, physical copies, and borrowing records while keeping business logic independent of storage implementation.

---

## Week 1: Core Implementation

The first phase focuses on building the foundation of the library lending system through domain modeling, in-memory repositories, and service-layer business logic.

### Features Implemented

- **Domain Models:** Designed `Book`, `Copy`, and `Loan` using Python dataclasses.
- **In-Memory Storage:** Implemented dictionary-based repositories for books, copies, and loans.
- **Book Checkout:** Checks out available copies and automatically assigns a due date 14 days later.
- **Book Returns:** Handles returns and makes physical copies available again.
- **Error Handling:** Handles unavailable copies, invalid loan IDs, duplicate records, and repeated returns.
- **Overdue Tracking:** Identifies active loans whose due dates have passed.
- **Unit Testing:** Comprehensive test coverage for normal operations, edge cases, and error scenarios.

---

## Project Structure

```text
ShelfSpace/
│
├── models.py                 # Domain dataclasses
├── store.py                  # In-memory repositories
├── library_service.py        # Business logic
│
├── tests/
│   ├── test_models.py
│   ├── test_store.py
│   └── test_library_service.py
│
├── README.md
├── requirements.txt
├── pytest.ini
└── .gitignore
```

---

## Architecture

ShelfSpace follows a layered architecture with clearly separated responsibilities:

| Layer | Responsibility |
|---|---|
| Domain Layer | Defines Book, Copy, and Loan entities. |
| Repository Layer | Manages in-memory data storage and retrieval. |
| Service Layer | Implements checkout, return, and overdue-loan business rules. |

This separation keeps business logic independent of storage implementation details, making future database integration easier.

---

## Tech Stack

- **Language:** Python
- **Data Modeling:** Python Dataclasses
- **Storage:** In-memory dictionaries
- **Testing:** Pytest

---

## Getting Started

### 1. Clone the Repository

```bash
git clone [<repository-url>](https://github.com/pulkit-sikri/ShelfSpace)
cd ShelfSpace
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

### 3. Activate the Virtual Environment

**Windows PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS:**

```bash
source .venv/bin/activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Run the Tests

```bash
python -m pytest -v
```

---

## Testing

The project currently includes **88 passing tests**, covering:

- Domain model creation and relationships.
- Repository operations and duplicate-record handling.
- Successful and unsuccessful checkout operations.
- Book return and repeated-return scenarios.
- Multiple-copy handling and independent loan lifecycles.
- Input validation and error handling.
- Loan due-date calculations.
- Overdue loan detection and date-boundary conditions.
- Rollback behavior during failed operations.

**Latest Test Results:**

| Metric | Result |
|---|---:|
| Total Tests | 88 |
| Passed | 88 |
| Failed | 0 |
| Skipped | 0 |
| Warnings | 0 |

---

## Current Scope

Week 1 establishes the core domain model and in-memory lending operations. The implementation deliberately avoids database and API dependencies, keeping the foundation simple, modular, and extensible.

Future development can build upon this foundation by introducing persistent storage, REST APIs, and additional library management capabilities.

---

**ShelfSpace — Week 1 Complete**
