"""Unit tests for the LibraryService business logic."""

from datetime import date, timedelta
import pytest

from library_service import (
    BookNotFoundError,
    DuplicateLoanIdError,
    LibraryService,
    LibraryServiceError,
    LoanAlreadyReturnedError,
    LoanNotFoundError,
    NoCopyAvailableError,
    RollbackError,
)
from models import Book, Copy, Loan
from store import BookRepository, CopyRepository, LoanRepository


@pytest.fixture
def repos():
    return {
        "book_repo": BookRepository(),
        "copy_repo": CopyRepository(),
        "loan_repo": LoanRepository(),
    }


@pytest.fixture
def service(repos):
    return LibraryService(
        book_repo=repos["book_repo"],
        copy_repo=repos["copy_repo"],
        loan_repo=repos["loan_repo"],
        date_provider=lambda: date(2026, 11, 21),
        id_generator=lambda: "LOAN-TEST-001",
    )


@pytest.fixture
def sample_book(repos):
    book = Book(
        title="Domain-Driven Design",
        author="Eric Evans",
        isbn="978-0321125217",
    )
    repos["book_repo"].add(book)
    return book


class TestExceptionHierarchy:
    def test_book_and_copy_exceptions_are_separate_subclasses(self):
        assert issubclass(BookNotFoundError, LibraryServiceError)
        assert issubclass(NoCopyAvailableError, LibraryServiceError)
        assert not issubclass(BookNotFoundError, NoCopyAvailableError)
        assert not issubclass(NoCopyAvailableError, BookNotFoundError)

    def test_unknown_isbn_raises_book_not_found_specifically(self, service):
        with pytest.raises(BookNotFoundError) as exc_info:
            service.checkout(isbn="978-0000000000", borrower_name="Alice")
        assert not isinstance(exc_info.value, NoCopyAvailableError)

    def test_existing_book_no_copies_raises_no_copy_available_specifically(
        self, service, sample_book
    ):
        with pytest.raises(NoCopyAvailableError) as exc_info:
            service.checkout(isbn=sample_book.isbn, borrower_name="Alice")
        assert not isinstance(exc_info.value, BookNotFoundError)


class TestCheckout:
    def test_successful_checkout(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        loan = service.checkout(isbn="978-0321125217", borrower_name="Alice")

        assert loan.loan_id == "LOAN-TEST-001"
        assert loan.copy == copy
        assert loan.borrower_name == "Alice"
        assert loan.due_date == date(2026, 11, 21) + timedelta(days=14)
        assert loan.returned is False

        # Verify copy status updated in repository
        updated_copy = repos["copy_repo"].get("COPY-001")
        assert updated_copy.is_available is False

        # Verify loan stored in repository
        stored_loan = repos["loan_repo"].get("LOAN-TEST-001")
        assert stored_loan == loan

    def test_checkout_custom_date(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        custom_date = date(2026, 12, 1)
        loan = service.checkout(
            isbn="978-0321125217",
            borrower_name="Bob",
            checkout_date=custom_date,
        )

        assert loan.due_date == date(2026, 12, 15)

    def test_checkout_leap_year_date_calculation(self, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
            date_provider=lambda: date(2024, 2, 20),
        )
        loan = svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")
        # 2024 is a leap year; 2024-02-20 + 14 days = 2024-03-05
        assert loan.due_date == date(2024, 3, 5)

    def test_checkout_trims_whitespace(self, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
        )
        loan = svc.checkout(isbn="  978-0321125217  ", borrower_name="  Alice Smith  ")
        assert loan.borrower_name == "Alice Smith"
        assert loan.copy.copy_id == "COPY-001"

    def test_checkout_book_not_found_raises_error(self, service):
        with pytest.raises(BookNotFoundError):
            service.checkout(isbn="978-0000000000", borrower_name="Alice")

    def test_checkout_no_copies_exist_raises_error(self, service, sample_book):
        with pytest.raises(NoCopyAvailableError):
            service.checkout(isbn=sample_book.isbn, borrower_name="Alice")

    def test_checkout_all_copies_unavailable_raises_error(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy)

        with pytest.raises(NoCopyAvailableError):
            service.checkout(isbn=sample_book.isbn, borrower_name="Alice")

    def test_checkout_selects_first_available_copy(self, repos, sample_book):
        copy1 = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        copy2 = Copy(copy_id="COPY-002", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy1)
        repos["copy_repo"].add(copy2)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
        )
        loan = svc.checkout(isbn=sample_book.isbn, borrower_name="Charlie")
        assert loan.copy.copy_id == "COPY-002"
        assert repos["copy_repo"].get("COPY-002").is_available is False

    def test_multiple_copies_of_same_isbn_checked_out_independently(
        self, repos, sample_book
    ):
        copy1 = Copy(copy_id="COPY-101", book=sample_book, is_available=True)
        copy2 = Copy(copy_id="COPY-102", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy1)
        repos["copy_repo"].add(copy2)

        counter = 0

        def sequential_id():
            nonlocal counter
            counter += 1
            return f"LOAN-{counter}"

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
            id_generator=sequential_id,
        )

        loan1 = svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")
        assert loan1.loan_id == "LOAN-1"
        assert loan1.copy.copy_id == "COPY-101"
        assert repos["copy_repo"].get("COPY-101").is_available is False
        assert repos["copy_repo"].get("COPY-102").is_available is True

        loan2 = svc.checkout(isbn=sample_book.isbn, borrower_name="Bob")
        assert loan2.loan_id == "LOAN-2"
        assert loan2.copy.copy_id == "COPY-102"
        assert repos["copy_repo"].get("COPY-102").is_available is False

        # Third checkout must fail because all copies are now checked out
        with pytest.raises(NoCopyAvailableError):
            svc.checkout(isbn=sample_book.isbn, borrower_name="Charlie")

    @pytest.mark.parametrize("invalid_isbn", ["", "   ", None, 12345, ["isbn"]])
    def test_checkout_invalid_isbn_raises_value_error(self, service, invalid_isbn):
        with pytest.raises(ValueError):
            service.checkout(isbn=invalid_isbn, borrower_name="Alice")

    @pytest.mark.parametrize("invalid_borrower", ["", "   ", None, 12345, {}])
    def test_checkout_invalid_borrower_raises_value_error(self, service, sample_book, invalid_borrower):
        with pytest.raises(ValueError):
            service.checkout(isbn=sample_book.isbn, borrower_name=invalid_borrower)

    @pytest.mark.parametrize("bad_id", ["", "   ", None, 100])
    def test_invalid_generated_loan_id_raises_value_error(self, repos, sample_book, bad_id):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
            id_generator=lambda: bad_id,
        )

        with pytest.raises(ValueError, match="Generated loan ID must be a non-empty string"):
            svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")

        # Copy remains available
        assert copy.is_available is True
        assert repos["loan_repo"].list_all() == []

    def test_cannot_checkout_copy_with_active_loan(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        # Existing active loan for this copy
        existing_loan = Loan(
            loan_id="LOAN-EXISTING",
            copy=copy,
            borrower_name="Pre-existing",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        repos["loan_repo"].add(existing_loan)

        with pytest.raises(NoCopyAvailableError):
            service.checkout(isbn=sample_book.isbn, borrower_name="Alice")

    def test_active_loan_collision_update_failure_restores_in_memory_state(
        self, repos, sample_book, monkeypatch
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        existing_loan = Loan(
            loan_id="LOAN-EXISTING",
            copy=copy,
            borrower_name="Pre-existing",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        repos["loan_repo"].add(existing_loan)

        def faulty_update(copy_obj):
            raise RuntimeError("Failed to sync copy status in repository")

        monkeypatch.setattr(repos["copy_repo"], "update", faulty_update)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
        )

        with pytest.raises(RuntimeError, match="Failed to sync copy status"):
            svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")

        assert copy.is_available is True

    def test_duplicate_loan_id_raises_error_and_preserves_copy_availability(
        self, repos, sample_book
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        existing_copy = Copy(copy_id="COPY-999", book=sample_book, is_available=False)
        repos["copy_repo"].add(existing_copy)
        existing_loan = Loan(
            loan_id="LOAN-DUPLICATE",
            copy=existing_copy,
            borrower_name="Existing Patron",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        repos["loan_repo"].add(existing_loan)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
            id_generator=lambda: "LOAN-DUPLICATE",
        )

        with pytest.raises(DuplicateLoanIdError):
            svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")

        # Copy must remain available both on the object and in repository
        assert copy.is_available is True
        assert repos["copy_repo"].get("COPY-001").is_available is True

    def test_failed_copy_update_during_checkout_restores_in_memory_availability(
        self, repos, sample_book, monkeypatch
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
        )

        def faulty_copy_update(copy_obj):
            raise RuntimeError("Copy repository update failure")

        monkeypatch.setattr(repos["copy_repo"], "update", faulty_copy_update)

        with pytest.raises(RuntimeError, match="Copy repository update failure"):
            svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")

        # In-memory copy must be restored to True
        assert copy.is_available is True
        # No loan created
        assert repos["loan_repo"].list_all() == []

    def test_failed_loan_creation_rolls_back_copy_availability(
        self, repos, sample_book, monkeypatch
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
        )

        def faulty_add(loan):
            raise RuntimeError("Database/Storage connection interrupted")

        monkeypatch.setattr(repos["loan_repo"], "add", faulty_add)

        with pytest.raises(RuntimeError, match="interrupted"):
            svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")

        # Copy availability must be restored to True both in memory and in repo
        assert copy.is_available is True
        assert repos["copy_repo"].get("COPY-001").is_available is True

    def test_checkout_rollback_failure_raises_rollback_error_preserving_cause(
        self, repos, sample_book, monkeypatch
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
        )

        update_calls = 0

        def flaky_copy_update(copy_obj):
            nonlocal update_calls
            update_calls += 1
            if update_calls > 1:
                raise RuntimeError("Rollback copy write failure")

        def faulty_loan_add(loan_obj):
            raise RuntimeError("Loan store failure")

        monkeypatch.setattr(repos["copy_repo"], "update", flaky_copy_update)
        monkeypatch.setattr(repos["loan_repo"], "add", faulty_loan_add)

        with pytest.raises(RollbackError) as exc_info:
            svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")

        assert "Rollback copy write failure" in str(exc_info.value)
        assert isinstance(exc_info.value.__cause__, RuntimeError)
        assert "Loan store failure" in str(exc_info.value.__cause__)

    def test_failed_checkout_invalid_input_does_not_corrupt_repositories(
        self, service, repos, sample_book
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        with pytest.raises(ValueError):
            service.checkout(isbn=sample_book.isbn, borrower_name="")

        # Ensure copy is still available and no loan exists
        assert repos["copy_repo"].get("COPY-001").is_available is True
        assert repos["loan_repo"].list_all() == []

    def test_sequential_checkouts_generate_unique_loan_ids(self, repos, sample_book):
        copy1 = Copy(copy_id="COPY-1", book=sample_book, is_available=True)
        copy2 = Copy(copy_id="COPY-2", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy1)
        repos["copy_repo"].add(copy2)

        # Use default UUID loan id generator
        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
        )

        loan1 = svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")
        loan2 = svc.checkout(isbn=sample_book.isbn, borrower_name="Bob")

        assert loan1.loan_id != loan2.loan_id
        assert len(repos["loan_repo"].list_all()) == 2


class TestReturn:
    def test_successful_return(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy)

        loan = Loan(
            loan_id="LOAN-100",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        repos["loan_repo"].add(loan)

        returned_loan = service.return_copy(loan_id="LOAN-100")

        assert returned_loan.returned is True
        assert returned_loan.copy.is_available is True

        # Verify persistence in repositories
        assert repos["loan_repo"].get("LOAN-100").returned is True
        assert repos["copy_repo"].get("COPY-001").is_available is True

    def test_return_trims_whitespace(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy)

        loan = Loan(
            loan_id="LOAN-100",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        repos["loan_repo"].add(loan)

        returned_loan = service.return_copy(loan_id="   LOAN-100   ")
        assert returned_loan.loan_id == "LOAN-100"
        assert returned_loan.returned is True

    def test_returning_one_copy_does_not_affect_other_checked_out_copies(
        self, repos, sample_book
    ):
        copy1 = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        copy2 = Copy(copy_id="COPY-002", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy1)
        repos["copy_repo"].add(copy2)

        loan1 = Loan(
            loan_id="LOAN-1",
            copy=copy1,
            borrower_name="Alice",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        loan2 = Loan(
            loan_id="LOAN-2",
            copy=copy2,
            borrower_name="Bob",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        repos["loan_repo"].add(loan1)
        repos["loan_repo"].add(loan2)

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
        )

        returned_loan1 = svc.return_copy(loan_id="LOAN-1")

        # Copy 1 and Loan 1 are returned and available
        assert returned_loan1.returned is True
        assert returned_loan1.copy.is_available is True
        assert repos["copy_repo"].get("COPY-001").is_available is True

        # Copy 2 and Loan 2 remain strictly unchanged (unavailable and unreturned)
        assert copy2.is_available is False
        assert repos["copy_repo"].get("COPY-002").is_available is False
        loan2_in_repo = repos["loan_repo"].get("LOAN-2")
        assert loan2_in_repo.returned is False

    def test_multiple_loans_for_same_copy_over_time_after_return(
        self, repos, sample_book
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        counter = 0

        def sequential_id():
            nonlocal counter
            counter += 1
            return f"LOAN-{counter}"

        svc = LibraryService(
            book_repo=repos["book_repo"],
            copy_repo=repos["copy_repo"],
            loan_repo=repos["loan_repo"],
            id_generator=sequential_id,
        )

        # 1. First borrow by Alice
        loan1 = svc.checkout(isbn=sample_book.isbn, borrower_name="Alice")
        assert loan1.loan_id == "LOAN-1"
        assert copy.is_available is False

        # 2. Return by Alice
        svc.return_copy(loan_id="LOAN-1")
        assert loan1.returned is True
        assert copy.is_available is True

        # 3. Second borrow of the same physical copy by Bob
        loan2 = svc.checkout(isbn=sample_book.isbn, borrower_name="Bob")
        assert loan2.loan_id == "LOAN-2"
        assert loan2.copy.copy_id == "COPY-001"
        assert copy.is_available is False
        assert loan1.returned is True
        assert loan2.returned is False

        # 4. Return by Bob
        svc.return_copy(loan_id="LOAN-2")
        assert loan2.returned is True
        assert copy.is_available is True

        # Both historical loans exist in repo and are marked returned
        all_loans = repos["loan_repo"].list_all()
        assert len(all_loans) == 2
        assert all(l.returned for l in all_loans)

    def test_return_nonexistent_loan_raises_error(self, service):
        with pytest.raises(LoanNotFoundError):
            service.return_copy(loan_id="NONEXISTENT-LOAN")

    def test_return_already_returned_loan_raises_error(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        loan = Loan(
            loan_id="LOAN-100",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 12, 1),
            returned=True,
        )
        repos["loan_repo"].add(loan)

        with pytest.raises(LoanAlreadyReturnedError):
            service.return_copy(loan_id="LOAN-100")

    @pytest.mark.parametrize("invalid_loan_id", ["", "   ", None, 12345, []])
    def test_return_invalid_loan_id_raises_value_error(self, service, invalid_loan_id):
        with pytest.raises(ValueError):
            service.return_copy(loan_id=invalid_loan_id)

    def test_failed_return_rolls_back_state(self, service, repos, sample_book, monkeypatch):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy)

        loan = Loan(
            loan_id="LOAN-100",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        repos["loan_repo"].add(loan)

        def faulty_copy_update(copy_obj):
            raise RuntimeError("Copy storage write error")

        monkeypatch.setattr(repos["copy_repo"], "update", faulty_copy_update)

        with pytest.raises(RuntimeError, match="Copy storage write error"):
            service.return_copy(loan_id="LOAN-100")

        # Loan and copy must both be rolled back to unreturned / unavailable state
        assert loan.returned is False
        assert copy.is_available is False
        assert repos["loan_repo"].get("LOAN-100").returned is False
        assert repos["copy_repo"].get("COPY-001").is_available is False

    def test_return_rollback_failure_raises_rollback_error_preserving_cause(
        self, service, repos, sample_book, monkeypatch
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy)

        loan = Loan(
            loan_id="LOAN-100",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 12, 1),
            returned=False,
        )
        repos["loan_repo"].add(loan)

        loan_update_calls = 0

        def flaky_loan_update(loan_obj):
            nonlocal loan_update_calls
            loan_update_calls += 1
            if loan_update_calls > 1:
                raise RuntimeError("Rollback loan update failure")

        def faulty_copy_update(copy_obj):
            raise RuntimeError("Copy storage write error")

        monkeypatch.setattr(repos["loan_repo"], "update", flaky_loan_update)
        monkeypatch.setattr(repos["copy_repo"], "update", faulty_copy_update)

        with pytest.raises(RollbackError) as exc_info:
            service.return_copy(loan_id="LOAN-100")

        assert "Rollback loan update failure" in str(exc_info.value)
        assert isinstance(exc_info.value.__cause__, RuntimeError)
        assert "Copy storage write error" in str(exc_info.value.__cause__)


class TestServiceConfiguration:
    def test_default_service_instantiation(self):
        svc = LibraryService()
        assert svc._book_repo is not None
        assert svc._copy_repo is not None
        assert svc._loan_repo is not None
        assert callable(svc._date_provider)
        assert callable(svc._id_generator)


class TestListOverdue:
    def test_empty_library_returns_empty_list(self, service):
        assert service.list_overdue(today=date(2026, 11, 21)) == []

    def test_active_loan_with_due_date_before_today_is_included(
        self, service, repos, sample_book
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy)

        overdue_loan = Loan(
            loan_id="LOAN-OVERDUE",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 11, 20),
            returned=False,
        )
        repos["loan_repo"].add(overdue_loan)

        today = date(2026, 11, 21)
        overdue_list = service.list_overdue(today=today)

        assert overdue_list == [overdue_loan]

    def test_loan_due_exactly_on_today_is_excluded(
        self, service, repos, sample_book
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy)

        due_today_loan = Loan(
            loan_id="LOAN-DUE-TODAY",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 11, 21),
            returned=False,
        )
        repos["loan_repo"].add(due_today_loan)

        today = date(2026, 11, 21)
        assert service.list_overdue(today=today) == []

    def test_loan_with_future_due_date_is_excluded(
        self, service, repos, sample_book
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        repos["copy_repo"].add(copy)

        future_loan = Loan(
            loan_id="LOAN-FUTURE",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 11, 22),
            returned=False,
        )
        repos["loan_repo"].add(future_loan)

        today = date(2026, 11, 21)
        assert service.list_overdue(today=today) == []

    def test_returned_loan_with_past_due_date_is_excluded(
        self, service, repos, sample_book
    ):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)

        past_returned_loan = Loan(
            loan_id="LOAN-RETURNED-PAST",
            copy=copy,
            borrower_name="Alice",
            due_date=date(2026, 11, 10),
            returned=True,
        )
        repos["loan_repo"].add(past_returned_loan)

        today = date(2026, 11, 21)
        assert service.list_overdue(today=today) == []

    def test_multiple_overdue_loans_are_all_returned(
        self, service, repos, sample_book
    ):
        copy1 = Copy(copy_id="COPY-001", book=sample_book, is_available=False)
        copy2 = Copy(copy_id="COPY-002", book=sample_book, is_available=False)
        copy3 = Copy(copy_id="COPY-003", book=sample_book, is_available=False)
        copy4 = Copy(copy_id="COPY-004", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy1)
        repos["copy_repo"].add(copy2)
        repos["copy_repo"].add(copy3)
        repos["copy_repo"].add(copy4)

        loan_overdue_1 = Loan(
            loan_id="LOAN-O1",
            copy=copy1,
            borrower_name="Alice",
            due_date=date(2026, 11, 10),
            returned=False,
        )
        loan_overdue_2 = Loan(
            loan_id="LOAN-O2",
            copy=copy2,
            borrower_name="Bob",
            due_date=date(2026, 11, 15),
            returned=False,
        )
        loan_due_today = Loan(
            loan_id="LOAN-TODAY",
            copy=copy3,
            borrower_name="Charlie",
            due_date=date(2026, 11, 21),
            returned=False,
        )
        loan_returned_past = Loan(
            loan_id="LOAN-RETURNED",
            copy=copy4,
            borrower_name="Diana",
            due_date=date(2026, 11, 5),
            returned=True,
        )
        repos["loan_repo"].add(loan_overdue_1)
        repos["loan_repo"].add(loan_overdue_2)
        repos["loan_repo"].add(loan_due_today)
        repos["loan_repo"].add(loan_returned_past)

        today = date(2026, 11, 21)
        results = service.list_overdue(today=today)

        assert len(results) == 2
        assert loan_overdue_1 in results
        assert loan_overdue_2 in results
        assert loan_due_today not in results
        assert loan_returned_past not in results

    @pytest.mark.parametrize("invalid_today", [None, "2026-11-21", 12345, []])
    def test_invalid_today_raises_value_error(self, service, invalid_today):
        with pytest.raises(ValueError):
            service.list_overdue(today=invalid_today)


class TestCatalogAndLoanQueries:
    def test_list_books_empty(self, service):
        assert service.list_books() == []

    def test_list_books_returns_all_books(self, service, repos, sample_book):
        second_book = Book(
            title="Clean Code",
            author="Robert C. Martin",
            isbn="978-0132350884",
        )
        repos["book_repo"].add(second_book)

        books = service.list_books()
        assert len(books) == 2
        assert sample_book in books
        assert second_book in books

    def test_get_loan_success(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)
        created = service.checkout(isbn=sample_book.isbn, borrower_name="Alice")

        fetched = service.get_loan(created.loan_id)
        assert fetched == created

    def test_get_loan_trims_whitespace(self, service, repos, sample_book):
        copy = Copy(copy_id="COPY-001", book=sample_book, is_available=True)
        repos["copy_repo"].add(copy)
        created = service.checkout(isbn=sample_book.isbn, borrower_name="Alice")

        fetched = service.get_loan(f"  {created.loan_id}  ")
        assert fetched == created

    def test_get_loan_unknown_raises_loan_not_found(self, service):
        with pytest.raises(LoanNotFoundError):
            service.get_loan("LOAN-DOES-NOT-EXIST")

    @pytest.mark.parametrize("invalid_id", ["", "   ", None, 123])
    def test_get_loan_invalid_id_raises_value_error(self, service, invalid_id):
        with pytest.raises(ValueError):
            service.get_loan(invalid_id)


class TestSearchBooks:
    def test_scoring_and_descending_order(self, service, repos):
        exact_title = Book(title="Python", author="John Smith", isbn="ISBN-1")  # 15
        title_and_author = Book(
            title="Learning Python", author="Python Author", isbn="ISBN-2"
        )  # 8
        partial_title = Book(
            title="Python Programming", author="Jane Doe", isbn="ISBN-3"
        )  # 5
        author_only = Book(
            title="Effective Java", author="Python Author", isbn="ISBN-4"
        )  # 3
        unrelated = Book(
            title="Clean Architecture", author="Robert C. Martin", isbn="ISBN-5"
        )  # 0

        for book in [unrelated, author_only, partial_title, title_and_author, exact_title]:
            repos["book_repo"].add(book)

        results = service.search_books("python")

        assert results == [
            exact_title,
            title_and_author,
            partial_title,
            author_only,
        ]
        assert unrelated not in results

    def test_exact_title_and_author_combined_score(self, service, repos):
        both = Book(title="Python", author="Python Master", isbn="ISBN-1")  # 18
        exact_only = Book(title="Python", author="Someone Else", isbn="ISBN-2")  # 15
        repos["book_repo"].add(exact_only)
        repos["book_repo"].add(both)

        results = service.search_books("python")
        assert results == [both, exact_only]

    def test_case_insensitive_and_whitespace_normalized(self, service, repos):
        book = Book(title="Python Programming", author="Guido van Rossum", isbn="ISBN-1")
        repos["book_repo"].add(book)

        assert service.search_books("  PYTHON   PROGRAMMING  ") == [book]
        assert service.search_books("gUiDo") == [book]

    def test_alphabetical_tie_breaking_on_equal_scores(self, service, repos):
        book_c = Book(title="Zebra Python", author="Author A", isbn="ISBN-3")  # 5
        book_a = Book(title="Alpha Python", author="Author B", isbn="ISBN-1")  # 5
        book_b = Book(title="Middle Python", author="Author C", isbn="ISBN-2")  # 5
        for book in [book_c, book_a, book_b]:
            repos["book_repo"].add(book)

        results = service.search_books("python")
        assert results == [book_a, book_b, book_c]

    def test_no_matching_books_returns_empty_list(self, service, repos, sample_book):
        assert service.search_books("quantum-computing") == []

    @pytest.mark.parametrize("invalid_query", ["", "   ", "\t\n", None, 42])
    def test_empty_or_invalid_query_raises_value_error(self, service, invalid_query):
        with pytest.raises(ValueError):
            service.search_books(invalid_query)

    def test_search_returns_at_most_top_10_results(self, service, repos):
        # 12 matching books; 1 exact match (15), 11 partial matches (5)
        exact = Book(title="Data", author="Author Z", isbn="ISBN-00")
        repos["book_repo"].add(exact)
        for i in range(1, 13):
            repos["book_repo"].add(
                Book(
                    title=f"Data Systems {i:02d}",
                    author=f"Author {i}",
                    isbn=f"ISBN-{i:02d}",
                )
            )

        results = service.search_books("data")
        assert len(results) == 10
        assert results[0] == exact
        assert results[1].title == "Data Systems 01"
        assert results[9].title == "Data Systems 09"


