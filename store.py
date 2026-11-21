"""
In-memory storage layer for ShelfSpace.

Provides repository abstractions for Book, Copy, and Loan entities,
isolating data access from business logic.
"""

from typing import Optional

from models import Book, Copy, Loan


class DuplicateRecordError(Exception):
    """Raised when attempting to add an entity with an existing unique identifier."""


class RecordNotFoundError(Exception):
    """Raised when an entity with the specified identifier is not found."""


class BookRepository:
    """In-memory repository for Book entities, keyed by ISBN."""

    def __init__(self) -> None:
        self._books: dict[str, Book] = {}

    def add(self, book: Book) -> None:
        """
        Add a new book to the repository.

        Raises:
            DuplicateRecordError: If a book with the same ISBN already exists.
        """
        if book.isbn in self._books:
            raise DuplicateRecordError(
                f"Book with ISBN '{book.isbn}' already exists."
            )
        self._books[book.isbn] = book

    def get(self, isbn: str) -> Optional[Book]:
        """Retrieve a book by its ISBN, or None if not found."""
        return self._books.get(isbn)

    def list_all(self) -> list[Book]:
        """Return a list of all stored books."""
        return list(self._books.values())


class CopyRepository:
    """In-memory repository for Copy entities, keyed by copy_id."""

    def __init__(self) -> None:
        self._copies: dict[str, Copy] = {}

    def add(self, copy: Copy) -> None:
        """
        Add a new physical copy to the repository.

        Raises:
            DuplicateRecordError: If a copy with the same copy_id already exists.
        """
        if copy.copy_id in self._copies:
            raise DuplicateRecordError(
                f"Copy with ID '{copy.copy_id}' already exists."
            )
        self._copies[copy.copy_id] = copy

    def get(self, copy_id: str) -> Optional[Copy]:
        """Retrieve a copy by its copy_id, or None if not found."""
        return self._copies.get(copy_id)

    def get_by_isbn(self, isbn: str) -> list[Copy]:
        """Retrieve all physical copies associated with a particular book ISBN."""
        return [copy for copy in self._copies.values() if copy.book.isbn == isbn]

    def list_all(self) -> list[Copy]:
        """Return a list of all stored copies."""
        return list(self._copies.values())

    def update(self, copy: Copy) -> None:
        """
        Update an existing copy record (e.g. availability status).

        Raises:
            RecordNotFoundError: If the copy does not exist in the repository.
        """
        if copy.copy_id not in self._copies:
            raise RecordNotFoundError(
                f"Copy with ID '{copy.copy_id}' does not exist."
            )
        self._copies[copy.copy_id] = copy


class LoanRepository:
    """In-memory repository for Loan entities, keyed by loan_id."""

    def __init__(self) -> None:
        self._loans: dict[str, Loan] = {}

    def add(self, loan: Loan) -> None:
        """
        Add a new loan record.

        Raises:
            DuplicateRecordError: If a loan with the same loan_id already exists.
        """
        if loan.loan_id in self._loans:
            raise DuplicateRecordError(
                f"Loan with ID '{loan.loan_id}' already exists."
            )
        self._loans[loan.loan_id] = loan

    def get(self, loan_id: str) -> Optional[Loan]:
        """Retrieve a loan by its loan_id, or None if not found."""
        return self._loans.get(loan_id)

    def list_all(self) -> list[Loan]:
        """Return a list of all stored loans."""
        return list(self._loans.values())

    def update(self, loan: Loan) -> None:
        """
        Update an existing loan record (e.g. marking as returned).

        Raises:
            RecordNotFoundError: If the loan does not exist in the repository.
        """
        if loan.loan_id not in self._loans:
            raise RecordNotFoundError(
                f"Loan with ID '{loan.loan_id}' does not exist."
            )
        self._loans[loan.loan_id] = loan
