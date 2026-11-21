"""
Library service layer for ShelfSpace.

Coordinates repository interactions and enforces lending business rules,
including checkout and return workflows.
"""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Optional
import uuid

from models import Loan
from store import BookRepository, CopyRepository, LoanRepository

LOAN_PERIOD_DAYS: int = 14


class LibraryServiceError(Exception):
    """Base exception for domain errors in LibraryService."""


class NoCopyAvailableError(LibraryServiceError):
    """Raised when no copy of the requested book is available for checkout."""


class BookNotFoundError(LibraryServiceError):
    """Raised when a requested book is not found in the catalog."""


class DuplicateLoanIdError(LibraryServiceError):
    """Raised when a generated or provided loan ID already exists."""


class LoanNotFoundError(LibraryServiceError):
    """Raised when a loan record is not found."""


class LoanAlreadyReturnedError(LibraryServiceError):
    """Raised when attempting to return a loan that has already been returned."""


class RollbackError(LibraryServiceError):
    """Raised when a state rollback operation fails during an abort sequence."""


class LibraryService:
    """Core service orchestrating library catalog and lending operations."""

    def __init__(
        self,
        book_repo: Optional[BookRepository] = None,
        copy_repo: Optional[CopyRepository] = None,
        loan_repo: Optional[LoanRepository] = None,
        date_provider: Optional[Callable[[], date]] = None,
        id_generator: Optional[Callable[[], str]] = None,
    ) -> None:
        """
        Initialize the library service with injected repositories.

        Args:
            book_repo: Repository managing Book entities.
            copy_repo: Repository managing Copy entities.
            loan_repo: Repository managing Loan entities.
            date_provider: Optional callable returning current date for testability.
            id_generator: Optional callable returning a unique loan ID string.
        """
        self._book_repo = book_repo if book_repo is not None else BookRepository()
        self._copy_repo = copy_repo if copy_repo is not None else CopyRepository()
        self._loan_repo = loan_repo if loan_repo is not None else LoanRepository()
        self._date_provider = date_provider or date.today
        self._id_generator = id_generator or (
            lambda: f"LOAN-{uuid.uuid4().hex[:8].upper()}"
        )

    def checkout(
        self,
        isbn: str,
        borrower_name: str,
        checkout_date: Optional[date] = None,
    ) -> Loan:
        """
        Check out an available copy of a book to a borrower.

        Args:
            isbn: ISBN of the requested book.
            borrower_name: Name of the patron borrowing the book.
            checkout_date: Optional specific checkout date (overrides date_provider).

        Returns:
            The created Loan record.

        Raises:
            ValueError: If input arguments are empty or invalid.
            BookNotFoundError: If the requested book is not found in the catalog.
            NoCopyAvailableError: If no physical copy is available for checkout.
            DuplicateLoanIdError: If the generated loan ID already exists.
            RollbackError: If a failure occurs during an abort/rollback operation.
        """
        if not isbn or not isinstance(isbn, str) or not isbn.strip():
            raise ValueError("ISBN must be a non-empty string.")
        if not borrower_name or not isinstance(borrower_name, str) or not borrower_name.strip():
            raise ValueError("Borrower name must be a non-empty string.")

        clean_isbn = isbn.strip()
        clean_borrower = borrower_name.strip()

        book = self._book_repo.get(clean_isbn)
        if book is None:
            raise BookNotFoundError(
                f"Book with ISBN '{clean_isbn}' not found in catalog."
            )

        copies = self._copy_repo.get_by_isbn(clean_isbn)
        available_copy = next((c for c in copies if c.is_available), None)
        if available_copy is None:
            raise NoCopyAvailableError(
                f"No available physical copy for '{book.title}' (ISBN: {clean_isbn})."
            )

        # Safety check: ensure no active loan exists for this physical copy
        active_loans = [
            l for l in self._loan_repo.list_all()
            if l.copy.copy_id == available_copy.copy_id and not l.returned
        ]
        if active_loans:
            original_avail = available_copy.is_available
            available_copy.is_available = False
            try:
                self._copy_repo.update(available_copy)
            except Exception:
                available_copy.is_available = original_avail
                raise
            raise NoCopyAvailableError(
                f"Copy '{available_copy.copy_id}' has an unresolved active loan."
            )

        # Determine effective date and loan period
        effective_date = checkout_date or self._date_provider()
        due_date = effective_date + timedelta(days=LOAN_PERIOD_DAYS)

        # Generate and validate loan ID before mutating copy availability
        loan_id = self._id_generator()
        if not loan_id or not isinstance(loan_id, str) or not loan_id.strip():
            raise ValueError("Generated loan ID must be a non-empty string.")
        clean_loan_id = loan_id.strip()

        if self._loan_repo.get(clean_loan_id) is not None:
            raise DuplicateLoanIdError(
                f"Loan with ID '{clean_loan_id}' already exists."
            )

        # Construct loan object
        loan = Loan(
            loan_id=clean_loan_id,
            copy=available_copy,
            borrower_name=clean_borrower,
            due_date=due_date,
            returned=False,
        )

        # Protect entire checkout persistence sequence
        original_copy_availability = available_copy.is_available
        copy_persisted = False

        available_copy.is_available = False
        try:
            self._copy_repo.update(available_copy)
            copy_persisted = True
            self._loan_repo.add(loan)
        except Exception as original_exc:
            # Restore in-memory copy availability
            available_copy.is_available = original_copy_availability
            # If the copy update was already written to repository, attempt rollback
            if copy_persisted:
                try:
                    self._copy_repo.update(available_copy)
                except Exception as rollback_err:
                    raise RollbackError(
                        f"Failed to rollback copy availability in repository: {rollback_err}"
                    ) from original_exc
            raise

        return loan

    def return_copy(self, loan_id: str) -> Loan:
        """
        Process the return of a borrowed copy.

        Args:
            loan_id: Unique identifier of the loan being closed.

        Returns:
            The updated Loan record with returned=True and copy.is_available=True.

        Raises:
            ValueError: If loan_id is empty or invalid.
            LoanNotFoundError: If the loan record does not exist.
            LoanAlreadyReturnedError: If the loan was already marked as returned.
            RollbackError: If a failure occurs during an abort/rollback operation.
        """
        if not loan_id or not isinstance(loan_id, str) or not loan_id.strip():
            raise ValueError("Loan ID must be a non-empty string.")

        clean_loan_id = loan_id.strip()
        loan = self._loan_repo.get(clean_loan_id)
        if loan is None:
            raise LoanNotFoundError(
                f"Loan with ID '{clean_loan_id}' not found."
            )

        if loan.returned:
            raise LoanAlreadyReturnedError(
                f"Loan with ID '{clean_loan_id}' has already been returned."
            )

        # Capture original state for rollback safeguard
        original_loan_returned = loan.returned
        original_copy_availability = loan.copy.is_available
        loan_persisted = False

        # Stage mutations
        loan.returned = True
        try:
            self._loan_repo.update(loan)
            loan_persisted = True
            loan.copy.is_available = True
            self._copy_repo.update(loan.copy)
        except Exception as original_exc:
            # Revert in-memory state
            loan.returned = original_loan_returned
            loan.copy.is_available = original_copy_availability
            # If loan was already updated in repository, rollback repository state
            if loan_persisted:
                try:
                    self._loan_repo.update(loan)
                except Exception as rollback_err:
                    raise RollbackError(
                        f"Failed to rollback loan state in repository: {rollback_err}"
                    ) from original_exc
            raise

        return loan

    def list_overdue(self, today: date) -> list[Loan]:
        """
        List all active loans whose due date is strictly before the given date.

        Args:
            today: Reference date to compare due dates against.

        Returns:
            A list of active (unreturned) Loan records where due_date < today.

        Raises:
            ValueError: If today is not a valid datetime.date instance.
        """
        if today is None or not isinstance(today, date):
            raise ValueError("today must be a datetime.date instance.")

        return [
            loan
            for loan in self._loan_repo.list_all()
            if not loan.returned and loan.due_date < today
        ]

