"""
Deterministic seed data for ShelfSpace.

Provides a varied catalog of books and physical copies for API demonstrations
and manual exploration. Seeding is idempotent and safe to run multiple times
against the same repository instances.
"""

from models import Book, Copy
from store import BookRepository, CopyRepository

# Each tuple: (isbn, title, author, available_copies, unavailable_copies)
SEED_CATALOG: list[tuple[str, str, str, int, int]] = [
    ("9780132350884", "Clean Code", "Robert C. Martin", 2, 0),
    ("9780134494166", "Clean Architecture", "Robert C. Martin", 2, 0),
    ("9780137081073", "The Clean Coder", "Robert C. Martin", 1, 0),
    ("9780201616224", "The Pragmatic Programmer", "Andrew Hunt, David Thomas", 2, 0),
    ("9780201485677", "Refactoring", "Martin Fowler", 2, 0),
    ("9780321125217", "Domain-Driven Design", "Eric Evans", 1, 0),
    ("9781491950357", "Designing Data-Intensive Applications", "Martin Kleppmann", 2, 0),
    ("9780201633610", "Design Patterns", "Erich Gamma, Richard Helm, Ralph Johnson, John Vlissides", 1, 0),
    ("9781492086895", "Software Architecture: The Hard Parts", "Neal Ford, Mark Richards", 1, 0),
    ("9780000000001", "Python", "Python Press", 2, 0),
    ("9781491946008", "Fluent Python", "Luciano Ramalho", 2, 0),
    ("9781449355739", "Learning Python", "Mark Lutz", 1, 0),
    ("9781590282755", "Python Programming", "John Zelle", 1, 0),
    ("9781492041139", "Data Science from Scratch", "Joel Grus", 1, 0),
    ("9780262046305", "Introduction to Algorithms", "Thomas H. Cormen", 2, 0),
    ("9780321573513", "Algorithms", "Robert Sedgewick, Kevin Wayne", 1, 0),
    ("9781985086593", "Operating Systems: Three Easy Pieces", "Remzi Arpaci-Dusseau", 1, 0),
    ("9781543057386", "Distributed Systems", "Maarten van Steen, Andrew S. Tanenbaum", 1, 0),
    ("9781492040347", "Database Internals", "Alex Petrov", 1, 0),
    ("9780201896831", "The Art of Computer Programming", "Donald E. Knuth", 0, 1),
    ("9780441172719", "Dune", "Frank Herbert", 2, 0),
    ("9780451524935", "1984", "George Orwell", 2, 0),
    ("9780062316097", "Sapiens: A Brief History of Humankind", "Yuval Noah Harari", 1, 0),
    ("9780735211292", "Atomic Habits", "James Clear", 1, 0),
]


def seed_library(
    book_repo: BookRepository,
    copy_repo: CopyRepository,
) -> tuple[int, int]:
    """
    Populate repositories with the deterministic ShelfSpace sample catalog.

    Idempotent: existing books (by ISBN) and copies (by copy_id) are skipped
    rather than raising DuplicateRecordError.

    Args:
        book_repo: Target BookRepository instance.
        copy_repo: Target CopyRepository instance.

    Returns:
        A tuple of (books_added, copies_added).
    """
    books_added = 0
    copies_added = 0

    for isbn, title, author, available_count, unavailable_count in SEED_CATALOG:
        book = book_repo.get(isbn)
        if book is None:
            book = Book(title=title, author=author, isbn=isbn)
            book_repo.add(book)
            books_added += 1

        total_copies = available_count + unavailable_count
        for index in range(1, total_copies + 1):
            copy_id = f"COPY-{isbn}-{index:02d}"
            if copy_repo.get(copy_id) is None:
                is_available = index <= available_count
                copy_repo.add(
                    Copy(copy_id=copy_id, book=book, is_available=is_available)
                )
                copies_added += 1

    return books_added, copies_added
