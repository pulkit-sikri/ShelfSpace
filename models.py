"""
Domain models for ShelfSpace.

Defines the core business entities representing books, physical copies,
and loan records in the library lending system.
"""

from dataclasses import dataclass
from datetime import date


@dataclass
class Book:
    """Represents bibliographic metadata for a book in the catalog."""

    title: str
    author: str
    isbn: str


@dataclass
class Copy:
    """Represents an individual physical inventory copy of a book."""

    copy_id: str
    book: Book
    is_available: bool = True


@dataclass
class Loan:
    """Represents a lending record tracking a borrowed copy."""

    loan_id: str
    copy: Copy
    borrower_name: str
    due_date: date
    returned: bool = False
