"""Unit tests for ShelfSpace domain models."""

from datetime import date

from models import Book, Copy, Loan


def test_book_instantiation():
    book = Book(
        title="Clean Architecture",
        author="Robert C. Martin",
        isbn="978-0134494166",
    )
    assert book.title == "Clean Architecture"
    assert book.author == "Robert C. Martin"
    assert book.isbn == "978-0134494166"


def test_book_equality():
    book1 = Book(title="Refactoring", author="Martin Fowler", isbn="978-0201485677")
    book2 = Book(title="Refactoring", author="Martin Fowler", isbn="978-0201485677")
    book3 = Book(title="Other Title", author="Martin Fowler", isbn="978-0201485677")

    assert book1 == book2
    assert book1 != book3


def test_copy_defaults_and_relationship():
    book = Book(
        title="The Pragmatic Programmer",
        author="Andrew Hunt, David Thomas",
        isbn="978-0201616224",
    )
    copy = Copy(copy_id="COPY-001", book=book)

    assert copy.copy_id == "COPY-001"
    assert copy.book == book
    assert copy.is_available is True


def test_copy_explicit_availability():
    book = Book(
        title="The Pragmatic Programmer",
        author="Andrew Hunt, David Thomas",
        isbn="978-0201616224",
    )
    copy = Copy(copy_id="COPY-002", book=book, is_available=False)
    assert copy.is_available is False


def test_copy_equality():
    book = Book(title="Book", author="Author", isbn="123")
    copy1 = Copy(copy_id="C-1", book=book, is_available=True)
    copy2 = Copy(copy_id="C-1", book=book, is_available=True)
    copy3 = Copy(copy_id="C-2", book=book, is_available=True)

    assert copy1 == copy2
    assert copy1 != copy3


def test_loan_defaults_and_relationship():
    book = Book(
        title="Refactoring",
        author="Martin Fowler",
        isbn="978-0201485677",
    )
    copy = Copy(copy_id="COPY-002", book=book, is_available=False)
    due = date(2026, 12, 15)
    loan = Loan(
        loan_id="LOAN-001",
        copy=copy,
        borrower_name="Jane Doe",
        due_date=due,
    )

    assert loan.loan_id == "LOAN-001"
    assert loan.copy == copy
    assert loan.borrower_name == "Jane Doe"
    assert loan.due_date == due
    assert loan.returned is False


def test_loan_explicit_returned():
    book = Book(title="Book", author="Author", isbn="123")
    copy = Copy(copy_id="C-1", book=book, is_available=True)
    loan = Loan(
        loan_id="LOAN-002",
        copy=copy,
        borrower_name="Jane Doe",
        due_date=date(2026, 12, 1),
        returned=True,
    )
    assert loan.returned is True


def test_loan_equality():
    book = Book(title="Book", author="Author", isbn="123")
    copy = Copy(copy_id="C-1", book=book, is_available=False)
    due = date(2026, 12, 1)

    loan1 = Loan(loan_id="L-1", copy=copy, borrower_name="Alice", due_date=due)
    loan2 = Loan(loan_id="L-1", copy=copy, borrower_name="Alice", due_date=due)
    loan3 = Loan(loan_id="L-2", copy=copy, borrower_name="Alice", due_date=due)

    assert loan1 == loan2
    assert loan1 != loan3
