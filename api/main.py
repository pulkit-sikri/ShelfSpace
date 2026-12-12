"""
FastAPI application factory and exception-to-HTTP mapping for ShelfSpace.
"""

from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api.routes import router
from data.seed import seed_library
from library_service import (
    BookNotFoundError,
    DuplicateLoanIdError,
    LibraryService,
    LoanAlreadyReturnedError,
    LoanNotFoundError,
    NoCopyAvailableError,
)
from store import BookRepository, CopyRepository, LoanRepository


def _build_default_service(seed: bool = True) -> LibraryService:
    """Create a fresh LibraryService with isolated in-memory repositories."""
    book_repo = BookRepository()
    copy_repo = CopyRepository()
    loan_repo = LoanRepository()
    if seed:
        seed_library(book_repo, copy_repo)
    return LibraryService(
        book_repo=book_repo,
        copy_repo=copy_repo,
        loan_repo=loan_repo,
    )


def _register_exception_handlers(app: FastAPI) -> None:
    """Map domain and validation exceptions to appropriate HTTP status codes."""

    @app.exception_handler(NoCopyAvailableError)
    async def no_copy_available_handler(
        request: Request, exc: NoCopyAvailableError
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(LoanAlreadyReturnedError)
    async def loan_already_returned_handler(
        request: Request, exc: LoanAlreadyReturnedError
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(DuplicateLoanIdError)
    async def duplicate_loan_id_handler(
        request: Request, exc: DuplicateLoanIdError
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(BookNotFoundError)
    async def book_not_found_handler(
        request: Request, exc: BookNotFoundError
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(LoanNotFoundError)
    async def loan_not_found_handler(
        request: Request, exc: LoanNotFoundError
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ValueError)
    async def value_error_handler(
        request: Request, exc: ValueError
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})


def create_app(
    service: Optional[LibraryService] = None,
    seed: bool = True,
) -> FastAPI:
    """
    Create and configure a ShelfSpace FastAPI application instance.

    Args:
        service: Optional pre-configured LibraryService for isolated testing.
        seed: Whether to seed the default repositories when service is omitted.

    Returns:
        Configured FastAPI application.
    """
    application = FastAPI(
        title="ShelfSpace API",
        description=(
            "REST API for the ShelfSpace library lending system, supporting book "
            "catalog browsing, relevance-ranked search, checkouts, and returns."
        ),
        version="2.0.0",
    )
    application.state.library_service = (
        service if service is not None else _build_default_service(seed=seed)
    )
    _register_exception_handlers(application)
    application.include_router(router)

    frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
    if frontend_dir.is_dir():
        application.mount(
            "/static",
            StaticFiles(directory=str(frontend_dir)),
            name="static",
        )

        @application.get("/", include_in_schema=False)
        async def serve_frontend() -> FileResponse:
            """Serve the ShelfSpace single-page frontend."""
            return FileResponse(frontend_dir / "index.html")

    return application


app = create_app()
