"""
HTTP route definitions for the ShelfSpace REST API.

All business rules and search scoring remain encapsulated in LibraryService;
routes handle request parsing, dependency injection, and response serialization.
"""

import math
from fastapi import APIRouter, Depends, Query, Request

from api.dependencies import get_library_service
from api.schemas import (
    BookResponse,
    CacheStatsResponse,
    CheckoutRequest,
    CheckoutResponse,
    ErrorResponse,
    LoanResponse,
    LoansListResponse,
    OverviewResponse,
    PaginatedBooksResponse,
    ReturnResponse,
    SearchResponse,
)
from library_service import LibraryService

router = APIRouter()


def _loan_to_response(loan, service: LibraryService) -> LoanResponse:
    is_overdue = not loan.returned and loan.due_date < service.current_date()
    return LoanResponse.from_domain(loan, is_overdue=is_overdue)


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
    availability = service.get_book_availability()
    normalized_query = " ".join(q.split())
    return SearchResponse(
        query=normalized_query,
        count=len(matches),
        results=[
            BookResponse.from_domain(
                book,
                total_copies=availability.get(book.isbn, (0, 0))[0],
                available_copies=availability.get(book.isbn, (0, 0))[1],
            )
            for book in matches
        ],
    )


@router.get(
    "/books/{isbn}",
    response_model=BookResponse,
    status_code=200,
    summary="Retrieve a book by ISBN",
    description="Returns bibliographic details and physical copy availability for a book.",
    responses={
        404: {"model": ErrorResponse, "description": "Book not found."},
        422: {"model": ErrorResponse, "description": "Invalid ISBN."},
    },
)
def get_book(
    isbn: str,
    service: LibraryService = Depends(get_library_service),
) -> BookResponse:
    """Retrieve a single book with copy availability counts."""
    book = service.get_book(isbn)
    total_copies, available_copies = service.get_book_availability().get(book.isbn, (0, 0))
    return BookResponse.from_domain(
        book,
        total_copies=total_copies,
        available_copies=available_copies,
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
    availability = service.get_book_availability()
    total = len(all_books)
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    start = (page - 1) * page_size
    end = start + page_size
    page_items = [
        BookResponse.from_domain(
            book,
            total_copies=availability.get(book.isbn, (0, 0))[0],
            available_copies=availability.get(book.isbn, (0, 0))[1],
        )
        for book in all_books[start:end]
    ]

    return PaginatedBooksResponse(
        items=page_items,
        page=page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
    )


@router.get(
    "/loans",
    response_model=LoansListResponse,
    status_code=200,
    summary="List all loans",
    description="Returns all loan records with overdue status indicators.",
)
def list_loans(
    service: LibraryService = Depends(get_library_service),
) -> LoansListResponse:
    """List all loan records."""
    loans = service.list_loans()
    items = [_loan_to_response(loan, service) for loan in reversed(loans)]
    return LoansListResponse(items=items, total=len(items))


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
    return _loan_to_response(loan, service)


@router.get(
    "/overview",
    response_model=OverviewResponse,
    status_code=200,
    summary="Get library inventory and lending overview",
    description="Returns real-time catalog, copy availability, and loan counts.",
)
def get_overview(
    request: Request,
    service: LibraryService = Depends(get_library_service),
) -> OverviewResponse:
    """Return real-time library overview metrics."""
    overview = service.get_library_overview()
    backend = getattr(request.app.state, "storage_backend", "unknown")
    return OverviewResponse(**overview, storage_backend=backend)


@router.get(
    "/stats",
    response_model=CacheStatsResponse,
    status_code=200,
    summary="Get search cache statistics",
    description="Returns cumulative hit/miss counts, current size, capacity, and hit rate for the LRU search cache.",
)
def get_stats(
    service: LibraryService = Depends(get_library_service),
) -> CacheStatsResponse:
    """Retrieve LRU search cache statistics."""
    return CacheStatsResponse(**service.get_cache_stats())
