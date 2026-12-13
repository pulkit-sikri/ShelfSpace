"""
Integration tests for SQLite persistence, configurable storage switching,
sold-out consistency, and concurrent checkout protection.

Uses real temporary file-based SQLite databases via pytest's tmp_path.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import sqlite3
import threading
from fastapi.testclient import TestClient
import pytest

from api.main import create_app
from data.seed import SEED_CATALOG
from database.sqlite_store import (
    SqliteBookRepository,
    SqliteCopyRepository,
    SqliteDatabase,
    SqliteLoanRepository,
)
from library_service import LibraryService, NoCopyAvailableError
from models import Book, Copy, Loan
from store import DuplicateRecordError, RecordNotFoundError


@pytest.fixture
def sqlite_db(tmp_path: Path) -> SqliteDatabase:
    db_file = tmp_path / "test_shelfspace.db"
    db = SqliteDatabase(db_path=db_file)
    db.init_schema()
    return db


class TestSqliteRepositories:
    def test_book_add_get_list_and_duplicate(self, sqlite_db: SqliteDatabase):
        repo = SqliteBookRepository(sqlite_db)
        book = Book(title="Clean Code", author="Robert C. Martin", isbn="9780132350884")
        repo.add(book)

        assert repo.get("9780132350884") == book
        assert repo.get("missing") is None
        assert repo.list_all() == [book]

        with pytest.raises(DuplicateRecordError):
            repo.add(book)

    def test_copy_crud_foreign_key_and_update(self, sqlite_db: SqliteDatabase):
        book_repo = SqliteBookRepository(sqlite_db)
        copy_repo = SqliteCopyRepository(sqlite_db)
        book = Book(title="Refactoring", author="Martin Fowler", isbn="9780201485677")

        # Foreign key must reject copy for unknown book
        orphan_copy = Copy(copy_id="COPY-ORPHAN", book=book, is_available=True)
        with pytest.raises(sqlite3.IntegrityError):
            copy_repo.add(orphan_copy)

        book_repo.add(book)
        copy = Copy(copy_id="COPY-001", book=book, is_available=True)
        copy_repo.add(copy)

        assert copy_repo.get("COPY-001") == copy
        assert copy_repo.get_by_isbn("9780201485677") == [copy]
        assert copy_repo.list_all() == [copy]

        with pytest.raises(DuplicateRecordError):
            copy_repo.add(copy)

        copy.is_available = False
        copy_repo.update(copy)
        assert copy_repo.get("COPY-001").is_available is False

        with pytest.raises(RecordNotFoundError):
            copy_repo.update(Copy(copy_id="NOPE", book=book, is_available=True))

    def test_loan_crud_date_roundtrip_and_foreign_key(self, sqlite_db: SqliteDatabase):
        book_repo = SqliteBookRepository(sqlite_db)
        copy_repo = SqliteCopyRepository(sqlite_db)
        loan_repo = SqliteLoanRepository(sqlite_db)

        book = Book(title="DDD", author="Eric Evans", isbn="ISBN-DDD")
        copy = Copy(copy_id="COPY-DDD", book=book, is_available=True)

        # Foreign key must reject loan for unknown copy
        with pytest.raises(sqlite3.IntegrityError):
            loan_repo.add(
                Loan(
                    loan_id="LOAN-BAD",
                    copy=copy,
                    borrower_name="Alice",
                    due_date=date(2026, 12, 26),
                )
            )

        book_repo.add(book)
        copy_repo.add(copy)

        loan = Loan(
            loan_id="LOAN-001",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 12, 26),
            returned=False,
        )
        loan_repo.add(loan)

        fetched = loan_repo.get("LOAN-001")
        assert fetched == loan
        assert isinstance(fetched.due_date, date)
        assert loan_repo.list_all() == [loan]

        with pytest.raises(DuplicateRecordError):
            loan_repo.add(loan)

        loan.returned = True
        loan_repo.update(loan)
        assert loan_repo.get("LOAN-001").returned is True

        with pytest.raises(RecordNotFoundError):
            loan_repo.update(
                Loan(
                    loan_id="LOAN-MISSING",
                    copy=copy,
                    borrower_name="Bob",
                    due_date=date(2026, 12, 26),
                )
            )


class TestSqlitePersistenceAndStorageConfig:
    def test_data_persists_across_service_recreation(self, tmp_path: Path):
        db_file = tmp_path / "persist.db"

        # Session 1: seed and check out a book
        db1 = SqliteDatabase(db_path=db_file)
        db1.init_schema()
        book_repo1 = SqliteBookRepository(db1)
        copy_repo1 = SqliteCopyRepository(db1)
        loan_repo1 = SqliteLoanRepository(db1)

        book = Book(title="Python", author="Python Press", isbn="ISBN-PY")
        copy = Copy(copy_id="COPY-PY-1", book=book, is_available=True)
        book_repo1.add(book)
        copy_repo1.add(copy)

        service1 = LibraryService(
            book_repo=book_repo1,
            copy_repo=copy_repo1,
            loan_repo=loan_repo1,
        )
        created_loan = service1.checkout(isbn="ISBN-PY", borrower_name="Jordan")

        # Session 2: completely new database wrapper, repositories, and service
        db2 = SqliteDatabase(db_path=db_file)
        db2.init_schema()
        service2 = LibraryService(
            book_repo=SqliteBookRepository(db2),
            copy_repo=SqliteCopyRepository(db2),
            loan_repo=SqliteLoanRepository(db2),
        )

        assert service2.list_books() == [book]
        persisted_loan = service2.get_loan(created_loan.loan_id)
        assert persisted_loan.borrower_name == "Jordan"
        assert persisted_loan.returned is False
        assert persisted_loan.copy.is_available is False

        # Return in session 2 persists
        service2.return_copy(created_loan.loan_id)
        assert SqliteCopyRepository(db2).get("COPY-PY-1").is_available is True

    def test_app_sqlite_storage_and_idempotent_seeding(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        db_file = tmp_path / "app_env.db"
        monkeypatch.setenv("SHELFSPACE_STORAGE", "sqlite")
        monkeypatch.setenv("SHELFSPACE_DB_PATH", str(db_file))

        # First startup seeds 24 books
        with TestClient(create_app()) as client1:
            resp1 = client1.get("/books?page=1&page_size=100")
            assert resp1.status_code == 200
            assert resp1.json()["total"] == len(SEED_CATALOG)
            checkout = client1.post(
                "/checkout",
                json={"isbn": "9780137081073", "borrower_name": "Sam"},
            )
            assert checkout.status_code == 201
            loan_id = checkout.json()["loan_id"]

        # Second startup against same SQLite DB must not duplicate books and must retain loan
        with TestClient(create_app()) as client2:
            resp2 = client2.get("/books?page=1&page_size=100")
            assert resp2.json()["total"] == len(SEED_CATALOG)
            assert client2.get(f"/loans/{loan_id}").status_code == 200
            # Single copy of 9780137081073 is still checked out -> 409
            conflict = client2.post(
                "/checkout",
                json={"isbn": "9780137081073", "borrower_name": "Taylor"},
            )
            assert conflict.status_code == 409


class TestSoldOutAndConcurrentCheckout:
    def test_sold_out_service_integration_with_real_sqlite(self, tmp_path: Path):
        db_file = tmp_path / "sold_out.db"
        db = SqliteDatabase(db_path=db_file)
        db.init_schema()

        book_repo = SqliteBookRepository(db)
        copy_repo = SqliteCopyRepository(db)
        loan_repo = SqliteLoanRepository(db)

        book = Book(title="Single Copy Book", author="Author A", isbn="ISBN-SOLO")
        copy = Copy(copy_id="COPY-SOLO-1", book=book, is_available=True)
        book_repo.add(book)
        copy_repo.add(copy)

        service = LibraryService(
            book_repo=book_repo,
            copy_repo=copy_repo,
            loan_repo=loan_repo,
        )

        loan = service.checkout(isbn="ISBN-SOLO", borrower_name="First Patron")
        assert loan.returned is False

        with pytest.raises(NoCopyAvailableError):
            service.checkout(isbn="ISBN-SOLO", borrower_name="Second Patron")

        # Database must remain consistent: 1 loan, copy unavailable
        assert len(loan_repo.list_all()) == 1
        assert copy_repo.get("COPY-SOLO-1").is_available is False

    def test_concurrent_checkout_last_copy_allows_only_one_winner(self, tmp_path: Path):
        db_file = tmp_path / "concurrent.db"
        setup_db = SqliteDatabase(db_path=db_file)
        setup_db.init_schema()

        book = Book(title="Concurrency Test Book", author="Author B", isbn="ISBN-RACE")
        copy = Copy(copy_id="COPY-RACE-1", book=book, is_available=True)
        SqliteBookRepository(setup_db).add(book)
        SqliteCopyRepository(setup_db).add(copy)

        barrier = threading.Barrier(2)

        def attempt_checkout(borrower: str) -> tuple[str, object]:
            # Each thread uses its own SqliteDatabase and LibraryService instance
            thread_db = SqliteDatabase(db_path=db_file)
            service = LibraryService(
                book_repo=SqliteBookRepository(thread_db),
                copy_repo=SqliteCopyRepository(thread_db),
                loan_repo=SqliteLoanRepository(thread_db),
            )
            barrier.wait(timeout=5.0)
            try:
                loan = service.checkout(isbn="ISBN-RACE", borrower_name=borrower)
                return ("success", loan.loan_id)
            except NoCopyAvailableError as exc:
                return ("no_copy", str(exc))

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_a = executor.submit(attempt_checkout, "Patron A")
            future_b = executor.submit(attempt_checkout, "Patron B")
            results = [future_a.result(timeout=10.0), future_b.result(timeout=10.0)]

        statuses = [r[0] for r in results]
        assert statuses.count("success") == 1
        assert statuses.count("no_copy") == 1

        # Verify database state: exactly 1 active loan and copy is unavailable
        verify_db = SqliteDatabase(db_path=db_file)
        loans = SqliteLoanRepository(verify_db).list_all()
        assert len(loans) == 1
        assert loans[0].copy.copy_id == "COPY-RACE-1"
        assert loans[0].returned is False
        assert SqliteCopyRepository(verify_db).get("COPY-RACE-1").is_available is False
