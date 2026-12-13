"""
Pydantic request and response schemas for the ShelfSpace REST API.

Translates between HTTP JSON payloads and ShelfSpace domain models
without exposing internal domain or repository representations.
"""

from datetime import date
from pydantic import BaseModel, Field, field_validator

from models import Book, Loan


class ErrorResponse(BaseModel):
    """Standard error response payload."""

    detail: str = Field(..., description="Human-readable explanation of the error.")


class BookResponse(BaseModel):
    """Public representation of a catalog book."""

    title: str = Field(..., description="Title of the book.")
    author: str = Field(..., description="Author(s) of the book.")
    isbn: str = Field(..., description="Unique ISBN identifier.")
    total_copies: int = Field(0, ge=0, description="Total physical copies in inventory.")
    available_copies: int = Field(0, ge=0, description="Currently available physical copies.")

    @classmethod
    def from_domain(
        cls,
        book: Book,
        total_copies: int = 0,
        available_copies: int = 0,
    ) -> "BookResponse":
        """Convert a domain Book entity into a BookResponse schema."""
        return cls(
            title=book.title,
            author=book.author,
            isbn=book.isbn,
            total_copies=total_copies,
            available_copies=available_copies,
        )


class CheckoutRequest(BaseModel):
    """Request payload for checking out a book."""

    isbn: str = Field(..., min_length=1, description="ISBN of the book to borrow.")
    borrower_name: str = Field(
        ..., min_length=1, description="Name of the patron borrowing the book."
    )

    @field_validator("isbn", "borrower_name")
    @classmethod
    def validate_non_whitespace(cls, value: str) -> str:
        """Ensure string fields are not blank whitespace."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank or whitespace-only.")
        return stripped


class LoanResponse(BaseModel):
    """Public representation of a loan record."""

    loan_id: str = Field(..., description="Unique loan identifier.")
    copy_id: str = Field(..., description="Identifier of the borrowed physical copy.")
    book: BookResponse = Field(..., description="Bibliographic details of the borrowed book.")
    borrower_name: str = Field(..., description="Name of the patron who borrowed the copy.")
    due_date: date = Field(..., description="Date the borrowed copy is due.")
    returned: bool = Field(..., description="Whether the copy has been returned.")
    is_overdue: bool = Field(False, description="Whether the loan is active and past due.")

    @classmethod
    def from_domain(cls, loan: Loan, is_overdue: bool = False) -> "LoanResponse":
        """Convert a domain Loan entity into a LoanResponse schema."""
        return cls(
            loan_id=loan.loan_id,
            copy_id=loan.copy.copy_id,
            book=BookResponse.from_domain(loan.copy.book),
            borrower_name=loan.borrower_name,
            due_date=loan.due_date,
            returned=loan.returned,
            is_overdue=is_overdue,
        )


class CheckoutResponse(LoanResponse):
    """Response payload returned after a successful checkout."""


class ReturnResponse(LoanResponse):
    """Response payload returned after a successful copy return."""

    message: str = Field(
        default="Copy returned successfully.",
        description="Confirmation message for the return operation.",
    )

    @classmethod
    def from_loan(cls, loan: Loan) -> "ReturnResponse":
        """Convert a returned domain Loan entity into a ReturnResponse schema."""
        return cls(
            loan_id=loan.loan_id,
            copy_id=loan.copy.copy_id,
            book=BookResponse.from_domain(loan.copy.book),
            borrower_name=loan.borrower_name,
            due_date=loan.due_date,
            returned=loan.returned,
            message=f"Loan '{loan.loan_id}' returned successfully.",
        )


class SearchResponse(BaseModel):
    """Response payload for relevance-ranked book search."""

    query: str = Field(..., description="Normalized search query.")
    count: int = Field(..., ge=0, description="Number of matching books returned.")
    results: list[BookResponse] = Field(
        ..., description="Up to 10 matching books ordered by descending relevance."
    )


class PaginatedBooksResponse(BaseModel):
    """Paginated response payload for listing catalog books."""

    items: list[BookResponse] = Field(..., description="Books on the current page.")
    page: int = Field(..., ge=1, description="Current 1-indexed page number.")
    page_size: int = Field(..., ge=1, description="Maximum number of items per page.")
    total: int = Field(..., ge=0, description="Total number of books in the catalog.")
    total_pages: int = Field(..., ge=0, description="Total number of available pages.")


class CacheStatsResponse(BaseModel):
    """Response payload for LRU search cache effectiveness statistics."""

    cache_hits: int = Field(..., ge=0, description="Cumulative number of cache hits.")
    cache_misses: int = Field(..., ge=0, description="Cumulative number of cache misses.")
    cache_size: int = Field(..., ge=0, description="Current number of cached search queries.")
    max_cache_size: int = Field(..., ge=1, description="Maximum configured cache capacity.")
    hit_rate: float = Field(..., ge=0.0, le=1.0, description="Cache hit ratio (0.0 to 1.0).")


class LoansListResponse(BaseModel):
    """Response payload for listing all library loans."""

    items: list[LoanResponse] = Field(..., description="List of loan records.")
    total: int = Field(..., ge=0, description="Total number of loan records.")


class OverviewResponse(BaseModel):
    """Response payload for overall library inventory and lending metrics."""

    total_books: int = Field(..., ge=0)
    total_copies: int = Field(..., ge=0)
    available_copies: int = Field(..., ge=0)
    unavailable_copies: int = Field(..., ge=0)
    active_loans: int = Field(..., ge=0)
    returned_loans: int = Field(..., ge=0)
    overdue_loans: int = Field(..., ge=0)
    storage_backend: str = Field(..., description="Active storage backend ('sqlite', 'memory', or 'custom').")
