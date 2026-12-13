"""
FastAPI application factory, storage configuration, and exception-to-HTTP mapping for ShelfSpace.
"""

from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api.routes import router
from data.seed import seed_library
from database.sqlite_store import (
    SqliteBookRepository,
    SqliteCopyRepository,
    SqliteDatabase,
    SqliteLoanRepository,
)
from library_service import (
    BookNotFoundError,
    DuplicateLoanIdError,
    LibraryService,
    LoanAlreadyReturnedError,
    LoanNotFoundError,
    NoCopyAvailableError,
)
from store import BookRepository, CopyRepository, LoanRepository

SUPPORTED_STORAGE_BACKENDS = ("sqlite", "memory")


def get_storage_backend(explicit_storage: Optional[str] = None) -> str:
    """Resolve the configured storage backend ('sqlite' or 'memory')."""
    raw = (
        explicit_storage
        if explicit_storage is not None
        else os.environ.get("SHELFSPACE_STORAGE", "sqlite")
    )
    backend = raw.strip().lower()
    if backend not in SUPPORTED_STORAGE_BACKENDS:
        raise ValueError(
            f"Unsupported SHELFSPACE_STORAGE '{raw}'. "
            f"Expected one of: {', '.join(SUPPORTED_STORAGE_BACKENDS)}."
        )
    return backend


def _build_default_service(
    seed: bool = True,
    storage: Optional[str] = None,
    db_path: Optional[str | Path] = None,
) -> tuple[LibraryService, Optional[SqliteDatabase]]:
    """Create a LibraryService backed by the configured storage implementation."""
    backend = get_storage_backend(storage)

    if backend == "sqlite":
        db = SqliteDatabase(db_path=db_path)
        db.init_schema()
        book_repo = SqliteBookRepository(db)
        copy_repo = SqliteCopyRepository(db)
        loan_repo = SqliteLoanRepository(db)
        if seed:
            seed_library(book_repo, copy_repo)
        service = LibraryService(
            book_repo=book_repo,
            copy_repo=copy_repo,
            loan_repo=loan_repo,
            transaction_manager=db.transaction,
        )
        return service, db

    book_repo = BookRepository()
    copy_repo = CopyRepository()
    loan_repo = LoanRepository()
    if seed:
        seed_library(book_repo, copy_repo)
    service = LibraryService(
        book_repo=book_repo,
        copy_repo=copy_repo,
        loan_repo=loan_repo,
    )
    return service, None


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
    storage: Optional[str] = None,
    db_path: Optional[str | Path] = None,
) -> FastAPI:
    """
    Create and configure a ShelfSpace FastAPI application instance.

    Args:
        service: Optional pre-configured LibraryService for isolated testing.
        seed: Whether to seed the default repositories when service is omitted.
        storage: Optional storage backend override ('sqlite' or 'memory').
        db_path: Optional SQLite database file path override.

    Returns:
        Configured FastAPI application.
    """
    if service is not None:
        resolved_service = service
        db_instance: Optional[SqliteDatabase] = None
        active_backend = "custom"
    else:
        active_backend = get_storage_backend(storage)
        resolved_service, db_instance = _build_default_service(
            seed=seed,
            storage=active_backend,
            db_path=db_path,
        )

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        if db_instance is not None:
            db_instance.init_schema()
        yield
        if db_instance is not None:
            db_instance.close()

    application = FastAPI(
        title="ShelfSpace API",
        description=(
            "REST API for the ShelfSpace library lending system, supporting book "
            "catalog browsing, relevance-ranked search, checkouts, returns, and cache stats."
        ),
        version="3.0.0",
        lifespan=lifespan,
    )
    application.state.library_service = resolved_service
    application.state.database = db_instance
    application.state.storage_backend = active_backend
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
