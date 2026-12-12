"""Dependency providers for the ShelfSpace REST API."""

from fastapi import Request

from library_service import LibraryService


def get_library_service(request: Request) -> LibraryService:
    """Retrieve the LibraryService instance bound to the current FastAPI app."""
    return request.app.state.library_service
