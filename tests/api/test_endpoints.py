"""
Integration tests for the ShelfSpace FastAPI REST API.

Uses FastAPI's TestClient against isolated application instances created
via create_app(), ensuring zero shared mutable state across tests.
"""

from fastapi.testclient import TestClient
import pytest

from api.main import create_app
from data.seed import SEED_CATALOG
from library_service import LibraryService
from models import Book, Copy
from store import BookRepository, CopyRepository, LoanRepository


@pytest.fixture
def seeded_client() -> TestClient:
    """Provide a TestClient backed by a freshly seeded, isolated in-memory app."""
    app = create_app(seed=True, storage="memory")
    return TestClient(app)


@pytest.fixture
def empty_client() -> TestClient:
    """Provide a TestClient backed by an empty, unseeded in-memory app."""
    app = create_app(seed=False, storage="memory")
    return TestClient(app)


class TestOpenAPIDocumentation:
    def test_docs_redoc_and_openapi_available(self, seeded_client: TestClient):
        assert seeded_client.get("/docs").status_code == 200
        assert seeded_client.get("/redoc").status_code == 200
        openapi_resp = seeded_client.get("/openapi.json")
        assert openapi_resp.status_code == 200
        schema = openapi_resp.json()
        assert schema["info"]["title"] == "ShelfSpace API"
        assert "/checkout" in schema["paths"]
        assert "/books" in schema["paths"]
        assert "/books/search" in schema["paths"]

    def test_frontend_static_hosting_and_index(self, seeded_client: TestClient):
        index_resp = seeded_client.get("/")
        assert index_resp.status_code == 200
        assert "Welcome to ShelfSpace" in index_resp.text

        css_resp = seeded_client.get("/static/style.css")
        assert css_resp.status_code == 200
        assert "ShelfSpace SaaS Design System" in css_resp.text

        js_resp = seeded_client.get("/static/app.js")
        assert js_resp.status_code == 200
        assert "apiRequest" in js_resp.text


class TestCheckoutEndpoint:
    def test_checkout_success(self, seeded_client: TestClient):
        response = seeded_client.post(
            "/checkout",
            json={"isbn": "9780132350884", "borrower_name": "Alex"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["loan_id"].startswith("LOAN-")
        assert data["copy_id"].startswith("COPY-9780132350884-")
        assert data["borrower_name"] == "Alex"
        assert data["returned"] is False
        assert data["book"]["isbn"] == "9780132350884"
        assert data["book"]["title"] == "Clean Code"
        assert "due_date" in data

    def test_checkout_unknown_book_returns_404(self, seeded_client: TestClient):
        response = seeded_client.post(
            "/checkout",
            json={"isbn": "9999999999999", "borrower_name": "Alex"},
        )
        assert response.status_code == 404
        assert "detail" in response.json()

    def test_checkout_no_available_copies_returns_409(self, seeded_client: TestClient):
        # 9780201896831 ("The Art of Computer Programming") is seeded with 0 available copies
        response = seeded_client.post(
            "/checkout",
            json={"isbn": "9780201896831", "borrower_name": "Alex"},
        )
        assert response.status_code == 409
        assert "detail" in response.json()

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"isbn": "9780132350884"},
            {"borrower_name": "Alex"},
            {"isbn": "", "borrower_name": "Alex"},
            {"isbn": "   ", "borrower_name": "Alex"},
            {"isbn": "9780132350884", "borrower_name": "   "},
        ],
    )
    def test_checkout_invalid_request_returns_422(
        self, seeded_client: TestClient, payload: dict
    ):
        response = seeded_client.post("/checkout", json=payload)
        assert response.status_code == 422


class TestReturnEndpoint:
    def test_return_success_and_copy_becomes_available(self, seeded_client: TestClient):
        # Book 9780137081073 ("The Clean Coder") has 1 available copy
        checkout_resp = seeded_client.post(
            "/checkout",
            json={"isbn": "9780137081073", "borrower_name": "Sam"},
        )
        assert checkout_resp.status_code == 201
        loan_id = checkout_resp.json()["loan_id"]

        # Second checkout should fail with 409 while copy is borrowed
        conflict_resp = seeded_client.post(
            "/checkout",
            json={"isbn": "9780137081073", "borrower_name": "Taylor"},
        )
        assert conflict_resp.status_code == 409

        # Return the loan
        return_resp = seeded_client.post(f"/return/{loan_id}")
        assert return_resp.status_code == 200
        return_data = return_resp.json()
        assert return_data["loan_id"] == loan_id
        assert return_data["returned"] is True
        assert "returned successfully" in return_data["message"]

        # Copy is now available again
        recheckout_resp = seeded_client.post(
            "/checkout",
            json={"isbn": "9780137081073", "borrower_name": "Taylor"},
        )
        assert recheckout_resp.status_code == 201

    def test_return_unknown_loan_returns_404(self, seeded_client: TestClient):
        response = seeded_client.post("/return/LOAN-NONEXISTENT")
        assert response.status_code == 404
        assert "detail" in response.json()

    def test_return_already_returned_loan_returns_409(self, seeded_client: TestClient):
        checkout_resp = seeded_client.post(
            "/checkout",
            json={"isbn": "9780132350884", "borrower_name": "Alex"},
        )
        loan_id = checkout_resp.json()["loan_id"]

        first_return = seeded_client.post(f"/return/{loan_id}")
        assert first_return.status_code == 200

        second_return = seeded_client.post(f"/return/{loan_id}")
        assert second_return.status_code == 409
        assert "detail" in second_return.json()


class TestLoanRetrievalEndpoint:
    def test_get_existing_loan(self, seeded_client: TestClient):
        checkout_resp = seeded_client.post(
            "/checkout",
            json={"isbn": "9780132350884", "borrower_name": "Jordan"},
        )
        created = checkout_resp.json()
        loan_id = created["loan_id"]

        get_resp = seeded_client.get(f"/loans/{loan_id}")
        assert get_resp.status_code == 200
        fetched = get_resp.json()
        assert fetched["loan_id"] == loan_id
        assert fetched["borrower_name"] == "Jordan"
        assert fetched["book"]["isbn"] == "9780132350884"
        assert fetched["returned"] is False

    def test_get_unknown_loan_returns_404(self, seeded_client: TestClient):
        response = seeded_client.get("/loans/LOAN-UNKNOWN-999")
        assert response.status_code == 404
        body = response.json()
        assert "detail" in body
        assert "LOAN-UNKNOWN-999" in body["detail"]


class TestBookListingAndPagination:
    def test_default_pagination_first_page(self, seeded_client: TestClient):
        response = seeded_client.get("/books")
        assert response.status_code == 200
        data = response.json()
        total_seeded = len(SEED_CATALOG)
        assert data["page"] == 1
        assert data["page_size"] == 10
        assert data["total"] == total_seeded
        assert data["total_pages"] == 3
        assert len(data["items"]) == 10

    def test_second_and_last_pages_have_no_duplicates(self, seeded_client: TestClient):
        page1 = seeded_client.get("/books?page=1&page_size=10").json()
        page2 = seeded_client.get("/books?page=2&page_size=10").json()
        page3 = seeded_client.get("/books?page=3&page_size=10").json()

        assert len(page1["items"]) == 10
        assert len(page2["items"]) == 10
        assert len(page3["items"]) == len(SEED_CATALOG) - 20

        all_isbns = [
            b["isbn"] for b in (page1["items"] + page2["items"] + page3["items"])
        ]
        assert len(all_isbns) == len(SEED_CATALOG)
        assert len(set(all_isbns)) == len(SEED_CATALOG)

    def test_page_beyond_range_returns_empty_items(self, seeded_client: TestClient):
        response = seeded_client.get("/books?page=10&page_size=10")
        assert response.status_code == 200
        data = response.json()
        assert data["items"] == []
        assert data["page"] == 10
        assert data["total"] == len(SEED_CATALOG)
        assert data["total_pages"] == 3

    def test_page_size_one_and_max(self, seeded_client: TestClient):
        resp_one = seeded_client.get("/books?page=1&page_size=1").json()
        assert len(resp_one["items"]) == 1
        assert resp_one["total_pages"] == len(SEED_CATALOG)

        resp_max = seeded_client.get("/books?page=1&page_size=100").json()
        assert len(resp_max["items"]) == len(SEED_CATALOG)
        assert resp_max["total_pages"] == 1

    @pytest.mark.parametrize(
        "query_string",
        [
            "page=0",
            "page=-1",
            "page_size=0",
            "page_size=-5",
            "page_size=101",
        ],
    )
    def test_invalid_pagination_params_return_422(
        self, seeded_client: TestClient, query_string: str
    ):
        response = seeded_client.get(f"/books?{query_string}")
        assert response.status_code == 422

    def test_empty_catalog_pagination(self, empty_client: TestClient):
        response = empty_client.get("/books?page=1&page_size=10")
        assert response.status_code == 200
        data = response.json()
        assert data == {
            "items": [],
            "page": 1,
            "page_size": 10,
            "total": 0,
            "total_pages": 0,
        }


class TestSearchEndpoint:
    def test_exact_title_ranks_above_partial_matches(self, seeded_client: TestClient):
        response = seeded_client.get("/books/search?q=python")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] >= 4
        titles = [book["title"] for book in data["results"]]
        assert titles[0] == "Python"
        assert "Fluent Python" in titles
        assert "Learning Python" in titles
        assert "Python Programming" in titles

    def test_common_word_and_author_matches(self, seeded_client: TestClient):
        response = seeded_client.get("/books/search?q=martin")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] >= 5
        authors = [book["author"] for book in data["results"]]
        assert any("Robert C. Martin" in a for a in authors)
        assert any("Martin Fowler" in a for a in authors)
        assert any("Martin Kleppmann" in a for a in authors)

    def test_case_insensitive_search(self, seeded_client: TestClient):
        lower_resp = seeded_client.get("/books/search?q=clean").json()
        upper_resp = seeded_client.get("/books/search?q=CLEAN").json()
        assert lower_resp["results"] == upper_resp["results"]
        assert lower_resp["count"] >= 3

    def test_no_results_returns_empty_list(self, seeded_client: TestClient):
        response = seeded_client.get("/books/search?q=xyznonexistent")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 0
        assert data["results"] == []

    def test_search_capped_at_top_10(self):
        book_repo = BookRepository()
        copy_repo = CopyRepository()
        loan_repo = LoanRepository()
        for i in range(15):
            book = Book(
                title=f"Systems Engineering Vol {i:02d}",
                author=f"Author {i}",
                isbn=f"ISBN-SYS-{i:02d}",
            )
            book_repo.add(book)
            copy_repo.add(Copy(copy_id=f"COPY-SYS-{i:02d}", book=book))

        service = LibraryService(
            book_repo=book_repo, copy_repo=copy_repo, loan_repo=loan_repo
        )
        client = TestClient(create_app(service=service))

        response = client.get("/books/search?q=systems")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 10
        assert len(data["results"]) == 10

    @pytest.mark.parametrize(
        "url",
        [
            "/books/search",
            "/books/search?q=",
            "/books/search?q=%20%20%20",
        ],
    )
    def test_empty_or_missing_query_returns_422(
        self, seeded_client: TestClient, url: str
    ):
        response = seeded_client.get(url)
        assert response.status_code == 422


class TestAppIsolation:
    def test_separate_apps_do_not_share_state(self):
        client_a = TestClient(create_app(seed=True, storage="memory"))
        client_b = TestClient(create_app(seed=True, storage="memory"))

        # Exhaust the single available copy of 9780137081073 in client_a
        resp_a = client_a.post(
            "/checkout",
            json={"isbn": "9780137081073", "borrower_name": "Alice"},
        )
        assert resp_a.status_code == 201
        loan_id = resp_a.json()["loan_id"]

        # client_b should still have its own available copy and no knowledge of loan_id
        assert client_b.get(f"/loans/{loan_id}").status_code == 404
        resp_b = client_b.post(
            "/checkout",
            json={"isbn": "9780137081073", "borrower_name": "Bob"},
        )
        assert resp_b.status_code == 201


class TestStatsEndpoint:
    def test_stats_initial_zero_requests(self, seeded_client: TestClient):
        resp = seeded_client.get("/stats")
        assert resp.status_code == 200
        assert resp.json() == {
            "cache_hits": 0,
            "cache_misses": 0,
            "cache_size": 0,
            "max_cache_size": 100,
            "hit_rate": 0.0,
        }

    def test_stats_updates_on_search_and_invalidation(self, seeded_client: TestClient):
        # First search: miss
        assert seeded_client.get("/books/search?q=python").status_code == 200
        # Second identical search: hit
        assert seeded_client.get("/books/search?q=PYTHON").status_code == 200

        stats = seeded_client.get("/stats").json()
        assert stats["cache_misses"] == 1
        assert stats["cache_hits"] == 1
        assert stats["cache_size"] == 1
        assert stats["hit_rate"] == 0.5

        # Checkout invalidates cache entries but preserves cumulative hits/misses
        checkout = seeded_client.post(
            "/checkout",
            json={"isbn": "9780132350884", "borrower_name": "Alex"},
        )
        assert checkout.status_code == 201

        stats_after = seeded_client.get("/stats").json()
        assert stats_after["cache_size"] == 0
        assert stats_after["cache_hits"] == 1
        assert stats_after["cache_misses"] == 1
        assert stats_after["hit_rate"] == 0.5


class TestRemasterEndpoints:
    def test_get_book_detail_and_availability(self, seeded_client: TestClient):
        resp = seeded_client.get("/books/9780132350884")
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "Clean Code"
        assert data["total_copies"] == 2
        assert data["available_copies"] == 2

        assert seeded_client.get("/books/9999999999999").status_code == 404

    def test_list_loans_and_overview(self, seeded_client: TestClient):
        overview_before = seeded_client.get("/overview").json()
        assert overview_before["total_books"] == len(SEED_CATALOG)
        assert overview_before["active_loans"] == 0
        assert overview_before["storage_backend"] == "memory"

        checkout = seeded_client.post(
            "/checkout",
            json={"isbn": "9780132350884", "borrower_name": "Alex"},
        )
        assert checkout.status_code == 201

        loans = seeded_client.get("/loans").json()
        assert loans["total"] == 1
        assert loans["items"][0]["borrower_name"] == "Alex"
        assert loans["items"][0]["returned"] is False

        overview_after = seeded_client.get("/overview").json()
        assert overview_after["active_loans"] == 1
        assert overview_after["available_copies"] == overview_before["available_copies"] - 1
