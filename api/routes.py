"""
HTTP route definitions for the ShelfSpace REST API.

All business rules and search scoring remain encapsulated in LibraryService;
routes handle request parsing, dependency injection, and response serialization.
"""

import math
from fastapi import APIRouter, Depends, Query

from api.dependencies import get_library_service
from api.schemas import (
    BookResponse,
    CheckoutRequest,
    CheckoutResponse,
    ErrorResponse,
    LoanResponse,
    PaginatedBooksResponse,
    ReturnResponse,
    SearchResponse,
)
from library_service import LibraryService

router = APIRouter()


@router.post(
    "/checkout",
    response_model=CheckoutResponse,
    status_code=201,
    summary="Check out a book copy",
    description="Assigns an available physical copy of the requested ISBN to a borrower.",
    responses={
        404: {"model": ErrorResponse, "description": "Book not found in catalog."},
        409: {"model": ErrorResponse, "description": "No available copy or duplicate loan ID."},
        422: {"model": ErrorResponse, "description": "Invalid request payload."},
    },
)
def checkout_book(
    payload: CheckoutRequest,
    service: LibraryService = Depends(get_library_service),
) -> CheckoutResponse:
    """Check out an available copy of a book."""
    loan = service.checkout(isbn=payload.isbn, borrower_name=payload.borrower_name)
    return CheckoutResponse.from_domain(loan)


@router.post(
    "/return/{loan_id}",
    response_model=ReturnResponse,
    status_code=200,
    summary="Return a borrowed book copy",
    description="Marks an active loan as returned and restores physical copy availability.",
    responses={
        404: {"model": ErrorResponse, "description": "Loan record not found."},
        409: {"model": ErrorResponse, "description": "Loan has already been returned."},
        422: {"model": ErrorResponse, "description": "Invalid loan ID."},
    },
)
def return_book(
    loan_id: str,
    service: LibraryService = Depends(get_library_service),
) -> ReturnResponse:
    """Return a borrowed physical copy for an existing loan."""
    loan = service.return_copy(loan_id=loan_id)
    return ReturnResponse.from_loan(loan)


@router.get(
    "/books/search",
    response_model=SearchResponse,
    status_code=200,
    summary="Search books by relevance",
    description=(
        "Searches catalog titles and authors case-insensitively using additive "
        "relevance scoring and returns up to the top 10 matching books."
    ),
    responses={
        422: {"model": ErrorResponse, "description": "Missing, empty, or invalid query."},
    },
)
def search_books(
    q: str = Query(..., min_length=1, description="Search query string."),
    service: LibraryService = Depends(get_library_service),
) -> SearchResponse:
    """Search books in the catalog using LibraryService relevance ranking."""
    matches = service.search_books(q)
    normalized_query = " ".join(q.split())
    return SearchResponse(
        query=normalized_query,
        count=len(matches),
        results=[BookResponse.from_domain(book) for book in matches],
    )


@router.get(
    "/books",
    response_model=PaginatedBooksResponse,
    status_code=200,
    summary="List catalog books",
    description="Returns a paginated list of books currently in the library catalog.",
    responses={
        422: {"model": ErrorResponse, "description": "Invalid pagination parameters."},
    },
)
def list_books(
    page: int = Query(1, ge=1, description="1-indexed page number."),
    page_size: int = Query(10, ge=1, le=100, description="Number of books per page (1-100)."),
    service: LibraryService = Depends(get_library_service),
) -> PaginatedBooksResponse:
    """Return a paginated slice of books from the catalog."""
    all_books = service.list_books()
    total = len(all_books)
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    start = (page - 1) * page_size
    end = start + page_size
    page_items = [BookResponse.from_domain(book) for book in all_books[start:end]]

    return PaginatedBooksResponse(
        items=page_items,
        page=page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
    )


@router.get(
    "/loans/{loan_id}",
    response_model=LoanResponse,
    status_code=200,
    summary="Retrieve a loan by ID",
    description="Fetches details for a specific loan record.",
    responses={
        404: {"model": ErrorResponse, "description": "Loan record not found."},
        422: {"model": ErrorResponse, "description": "Invalid loan ID."},
    },
)
def get_loan(
    loan_id: str,
    service: LibraryService = Depends(get_library_service),
) -> LoanResponse:
    """Retrieve a loan record by its unique identifier."""
    loan = service.get_loan(loan_id=loan_id)
    return LoanResponse.from_domain(loan)
