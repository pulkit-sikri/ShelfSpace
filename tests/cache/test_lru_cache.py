"""Tests for LRUCache and LibraryService search cache integration."""

import threading
import pytest

from cache.lru_cache import LRUCache
from library_service import (
    BookNotFoundError,
    LibraryService,
    LoanNotFoundError,
    NoCopyAvailableError,
)
from models import Book, Copy
from store import BookRepository, CopyRepository, LoanRepository


class CountingBookRepository(BookRepository):
    """Instrumented BookRepository counting list_all() database/store scans."""

    def __init__(self) -> None:
        super().__init__()
        self.list_all_calls = 0

    def list_all(self) -> list[Book]:
        self.list_all_calls += 1
        return super().list_all()


class TestLRUCacheUnit:
    def test_invalid_max_size_raises_value_error(self):
        for bad in [0, -1, True, "10"]:
            with pytest.raises(ValueError):
                LRUCache(max_size=bad)  # type: ignore[arg-type]

    def test_hit_miss_and_lru_eviction(self):
        cache = LRUCache(max_size=2)
        assert cache.get("a") is None

        cache.put("a", [1])
        cache.put("b", [2])
        # Access "a" so "b" becomes least recently used
        assert cache.get("a") == [1]

        # Adding "c" must evict "b", keeping "a" and "c"
        cache.put("c", [3])
        assert cache.get("b") is None
        assert cache.get("a") == [1]
        assert cache.get("c") == [3]

        stats = cache.stats()
        assert stats["cache_hits"] == 3
        assert stats["cache_misses"] == 2
        assert stats["cache_size"] == 2
        assert stats["max_cache_size"] == 2
        assert stats["hit_rate"] == 0.6

    def test_invalidate_clears_entries_but_preserves_cumulative_stats(self):
        cache = LRUCache(max_size=5)
        cache.put("k1", "v1")
        assert cache.get("k1") == "v1"
        assert cache.get("missing") is None

        cache.invalidate()
        assert cache.stats()["cache_size"] == 0
        assert cache.stats()["cache_hits"] == 1
        assert cache.stats()["cache_misses"] == 1
        assert cache.get("k1") is None

    def test_concurrent_cache_access_is_thread_safe(self):
        cache = LRUCache(max_size=10)
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            try:
                for i in range(50):
                    key = f"q-{(idx + i) % 15}"
                    cache.put(key, [i])
                    cache.get(key)
                    if i % 20 == 0:
                        cache.stats()
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []
        assert cache.stats()["cache_size"] <= 10


class TestLibraryServiceCacheIntegration:
    @pytest.fixture
    def instrumented_service(self):
        book_repo = CountingBookRepository()
        copy_repo = CopyRepository()
        loan_repo = LoanRepository()

        b1 = Book(title="Python", author="Python Press", isbn="ISBN-1")
        b2 = Book(title="Clean Code", author="Robert C. Martin", isbn="ISBN-2")
        b3 = Book(title="Refactoring", author="Martin Fowler", isbn="ISBN-3")
        for b in [b1, b2, b3]:
            book_repo.add(b)

        copy_repo.add(Copy(copy_id="C-1", book=b1, is_available=True))
        copy_repo.add(Copy(copy_id="C-2", book=b2, is_available=False))

        cache = LRUCache(max_size=2)
        service = LibraryService(
            book_repo=book_repo,
            copy_repo=copy_repo,
            loan_repo=loan_repo,
            search_cache=cache,
        )
        return service, book_repo, cache

    def test_repeated_normalized_search_hits_cache_and_skips_repo_scan(
        self, instrumented_service
    ):
        service, book_repo, _ = instrumented_service

        first = service.search_books("python")
        assert len(first) == 1
        assert book_repo.list_all_calls == 1

        # Case and whitespace normalized equivalent must hit cache with 0 repo scans
        second = service.search_books("  PYTHON  ")
        assert second == first
        assert book_repo.list_all_calls == 1

        stats = service.get_cache_stats()
        assert stats["cache_misses"] == 1
        assert stats["cache_hits"] == 1

    def test_mutating_returned_results_does_not_corrupt_cache(self, instrumented_service):
        service, _, _ = instrumented_service

        first = service.search_books("python")
        first[0].title = "MUTATED"
        first.clear()

        second = service.search_books("python")
        assert len(second) == 1
        assert second[0].title == "Python"

    def test_lru_eviction_in_service_search(self, instrumented_service):
        service, book_repo, _ = instrumented_service

        service.search_books("python")      # miss -> calls=1, cache=[python]
        service.search_books("clean")       # miss -> calls=2, cache=[python, clean]
        service.search_books("python")      # hit  -> calls=2, cache=[clean, python]
        service.search_books("refactoring") # miss -> calls=3, evicts 'clean'

        assert book_repo.list_all_calls == 3
        service.search_books("clean")       # miss because 'clean' was evicted
        assert book_repo.list_all_calls == 4

    def test_successful_checkout_and_return_invalidate_cache(self, instrumented_service):
        service, book_repo, _ = instrumented_service

        service.search_books("python")
        assert book_repo.list_all_calls == 1
        assert service.get_cache_stats()["cache_size"] == 1

        loan = service.checkout(isbn="ISBN-1", borrower_name="Alice")
        assert service.get_cache_stats()["cache_size"] == 0

        # Next search must scan repository again
        service.search_books("python")
        assert book_repo.list_all_calls == 2
        assert service.get_cache_stats()["cache_size"] == 1

        service.return_copy(loan.loan_id)
        assert service.get_cache_stats()["cache_size"] == 0

        service.search_books("python")
        assert book_repo.list_all_calls == 3

    def test_failed_checkout_and_return_do_not_invalidate_cache(self, instrumented_service):
        service, book_repo, _ = instrumented_service

        service.search_books("python")
        assert service.get_cache_stats()["cache_size"] == 1

        with pytest.raises(BookNotFoundError):
            service.checkout(isbn="UNKNOWN", borrower_name="Alice")
        with pytest.raises(NoCopyAvailableError):
            service.checkout(isbn="ISBN-2", borrower_name="Alice")
        with pytest.raises(LoanNotFoundError):
            service.return_copy("LOAN-UNKNOWN")

        # Cache entry must still be intact and hit on repeat
        assert service.get_cache_stats()["cache_size"] == 1
        service.search_books("python")
        assert book_repo.list_all_calls == 1
