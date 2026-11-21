"""Unit tests for ShelfSpace storage repositories."""

from datetime import date
import pytest

from models import Book, Copy, Loan
from store import (
    BookRepository,
    CopyRepository,
    DuplicateRecordError,
    LoanRepository,
    RecordNotFoundError,
)


@pytest.fixture
def sample_book():
    return Book(
        title="Refactoring",
        author="Martin Fowler",
        isbn="978-0201485677",
    )


@pytest.fixture
def sample_copy(sample_book):
    return Copy(copy_id="COPY-001", book=sample_book, is_available=True)


class TestBookRepository:
    def test_new_repository_is_empty(self):
        repo = BookRepository()
        assert repo.list_all() == []

    def test_add_and_get_book(self, sample_book):
        repo = BookRepository()
        repo.add(sample_book)

        retrieved = repo.get(sample_book.isbn)
        assert retrieved == sample_book

    def test_get_nonexistent_book_returns_none(self):
        repo = BookRepository()
        assert repo.get("non-existent-isbn") is None

    def test_add_duplicate_book_raises_error(self, sample_book):
        repo = BookRepository()
        repo.add(sample_book)

        duplicate = Book(
            title="Refactoring Second Edition",
            author="Martin Fowler",
            isbn="978-0201485677",
        )
        with pytest.raises(DuplicateRecordError):
            repo.add(duplicate)

    def test_list_all_books(self, sample_book):
        repo = BookRepository()
        book2 = Book(
            title="Clean Architecture",
            author="Robert C. Martin",
            isbn="978-0134494166",
        )
        repo.add(sample_book)
        repo.add(book2)

        all_books = repo.list_all()
        assert len(all_books) == 2
        assert sample_book in all_books
        assert book2 in all_books

    def test_repository_instances_are_isolated(self, sample_book):
        repo1 = BookRepository()
        repo2 = BookRepository()

        repo1.add(sample_book)
        assert repo1.get(sample_book.isbn) == sample_book
        assert repo2.get(sample_book.isbn) is None


class TestCopyRepository:
    def test_new_repository_is_empty(self):
        repo = CopyRepository()
        assert repo.list_all() == []

    def test_add_and_get_copy(self, sample_copy):
        repo = CopyRepository()
        repo.add(sample_copy)

        retrieved = repo.get("COPY-001")
        assert retrieved == sample_copy

    def test_get_nonexistent_copy_returns_none(self):
        repo = CopyRepository()
        assert repo.get("NONEXISTENT") is None

    def test_add_duplicate_copy_raises_error(self, sample_copy):
        repo = CopyRepository()
        repo.add(sample_copy)

        with pytest.raises(DuplicateRecordError):
            repo.add(sample_copy)

    def test_multiple_copies_for_same_isbn(self, sample_book):
        repo = CopyRepository()
        copy1 = Copy(copy_id="COPY-001", book=sample_book)
        copy2 = Copy(copy_id="COPY-002", book=sample_book)

        repo.add(copy1)
        repo.add(copy2)

        copies = repo.get_by_isbn(sample_book.isbn)
        assert len(copies) == 2
        assert copy1 in copies
        assert copy2 in copies

    def test_get_by_isbn_filters_only_matching_book(self, sample_book):
        repo = CopyRepository()
        other_book = Book(
            title="Clean Architecture",
            author="Robert C. Martin",
            isbn="978-0134494166",
        )
        copy_sample1 = Copy(copy_id="C-1", book=sample_book)
        copy_sample2 = Copy(copy_id="C-2", book=sample_book)
        copy_other = Copy(copy_id="C-3", book=other_book)

        repo.add(copy_sample1)
        repo.add(copy_sample2)
        repo.add(copy_other)

        assert len(repo.list_all()) == 3
        sample_copies = repo.get_by_isbn(sample_book.isbn)
        assert len(sample_copies) == 2
        assert copy_sample1 in sample_copies
        assert copy_sample2 in sample_copies
        assert copy_other not in sample_copies

    def test_get_by_isbn_empty_when_no_copies(self):
        repo = CopyRepository()
        assert repo.get_by_isbn("978-0000000000") == []

    def test_update_existing_copy(self, sample_copy):
        repo = CopyRepository()
        repo.add(sample_copy)

        sample_copy.is_available = False
        repo.update(sample_copy)

        retrieved = repo.get("COPY-001")
        assert retrieved is not None
        assert retrieved.is_available is False

        # Update back to available
        sample_copy.is_available = True
        repo.update(sample_copy)
        assert repo.get("COPY-001").is_available is True

    def test_update_nonexistent_copy_raises_error(self, sample_copy):
        repo = CopyRepository()
        with pytest.raises(RecordNotFoundError):
            repo.update(sample_copy)


class TestLoanRepository:
    def test_new_repository_is_empty(self):
        repo = LoanRepository()
        assert repo.list_all() == []

    def test_add_and_get_loan(self, sample_copy):
        repo = LoanRepository()
        loan = Loan(
            loan_id="LOAN-100",
            copy=sample_copy,
            borrower_name="Bob",
            due_date=date(2026, 12, 1),
        )
        repo.add(loan)

        retrieved = repo.get("LOAN-100")
        assert retrieved == loan

    def test_get_nonexistent_loan_returns_none(self):
        repo = LoanRepository()
        assert repo.get("NONEXISTENT") is None

    def test_add_duplicate_loan_raises_error(self, sample_copy):
        repo = LoanRepository()
        loan = Loan(
            loan_id="LOAN-100",
            copy=sample_copy,
            borrower_name="Bob",
            due_date=date(2026, 12, 1),
        )
        repo.add(loan)

        with pytest.raises(DuplicateRecordError):
            repo.add(loan)

    def test_update_loan(self, sample_copy):
        repo = LoanRepository()
        loan = Loan(
            loan_id="LOAN-100",
            copy=sample_copy,
            borrower_name="Bob",
            due_date=date(2026, 12, 1),
        )
        repo.add(loan)

        loan.returned = True
        repo.update(loan)

        retrieved = repo.get("LOAN-100")
        assert retrieved is not None
        assert retrieved.returned is True

    def test_update_nonexistent_loan_raises_error(self, sample_copy):
        repo = LoanRepository()
        loan = Loan(
            loan_id="LOAN-999",
            copy=sample_copy,
            borrower_name="Bob",
            due_date=date(2026, 12, 1),
        )
        with pytest.raises(RecordNotFoundError):
            repo.update(loan)

    def test_list_all_loans(self, sample_copy):
        repo = LoanRepository()
        loan1 = Loan(
            loan_id="LOAN-1",
            copy=sample_copy,
            borrower_name="Alice",
            due_date=date(2026, 12, 1),
        )
        loan2 = Loan(
            loan_id="LOAN-2",
            copy=sample_copy,
            borrower_name="Charlie",
            due_date=date(2026, 12, 15),
        )
        repo.add(loan1)
        repo.add(loan2)

        all_loans = repo.list_all()
        assert len(all_loans) == 2
        assert loan1 in all_loans
        assert loan2 in all_loans
