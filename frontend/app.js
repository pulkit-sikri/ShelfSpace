/**
 * ShelfSpace Frontend Application
 * Connects to the same-origin FastAPI REST API using the Fetch API.
 */

const state = {
  activeView: "dashboard",
  page: 1,
  pageSize: 10,
  totalBooks: 0,
  totalPages: 0,
  searchQuery: "",
  sessionLoans: [], // Loans created or looked up during this browser session
  lastCreatedLoanId: null,
  catalogueRequestId: 0,
};

// ---------------------------------------------------------------------------
// API Client Helpers
// ---------------------------------------------------------------------------

async function apiRequest(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    });
  } catch (networkErr) {
    throw new Error("Unable to reach the ShelfSpace server. Please check that the API is running.");
  }

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  }

  if (!response.ok) {
    let message = `Request failed (HTTP ${response.status}).`;
    if (data && typeof data.detail === "string") {
      message = data.detail;
    } else if (data && Array.isArray(data.detail) && data.detail.length > 0) {
      message = data.detail.map((err) => err.msg || "Invalid input").join("; ");
    }
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return data;
}

const api = {
  getBooks: (page, pageSize) =>
    apiRequest(`/books?page=${encodeURIComponent(page)}&page_size=${encodeURIComponent(pageSize)}`),
  searchBooks: (query) =>
    apiRequest(`/books/search?q=${encodeURIComponent(query)}`),
  checkout: (isbn, borrowerName) =>
    apiRequest("/checkout", {
      method: "POST",
      body: JSON.stringify({ isbn, borrower_name: borrowerName }),
    }),
  returnCopy: (loanId) =>
    apiRequest(`/return/${encodeURIComponent(loanId)}`, {
      method: "POST",
    }),
  getLoan: (loanId) =>
    apiRequest(`/loans/${encodeURIComponent(loanId)}`),
};

// ---------------------------------------------------------------------------
// DOM Helpers & Notifications
// ---------------------------------------------------------------------------

const $ = (selector) => document.querySelector(selector);

function showToast(message, variant = "default") {
  const region = $("#toast-region");
  const toast = document.createElement("div");
  toast.className = `toast${variant !== "default" ? ` toast--${variant}` : ""}`;
  toast.textContent = message;
  region.appendChild(toast);

  window.setTimeout(() => {
    toast.remove();
  }, 3500);
}

function setAlert(element, message, variant = "error") {
  if (!message) {
    element.hidden = true;
    element.textContent = "";
    element.className = "alert";
    return;
  }
  element.textContent = message;
  element.className = `alert alert--${variant}`;
  element.hidden = false;
}

function setButtonLoading(button, isLoading, loadingText, idleText) {
  button.disabled = isLoading;
  const spinner = button.querySelector(".btn__spinner");
  const label = button.querySelector(".btn__label");
  if (spinner) spinner.hidden = !isLoading;
  if (label) label.textContent = isLoading ? loadingText : idleText;
}

function createBookCard(book, rankIndex = null) {
  const card = document.createElement("article");
  card.className = "book-card";

  const top = document.createElement("div");
  top.className = "book-card__top";

  const info = document.createElement("div");
  const title = document.createElement("h3");
  title.className = "book-card__title";
  title.textContent = book.title;

  const author = document.createElement("p");
  author.className = "book-card__author";
  author.textContent = book.author;

  info.append(title, author);
  top.appendChild(info);

  if (rankIndex !== null) {
    const badge = document.createElement("span");
    badge.className = "book-card__rank";
    badge.textContent = `Rank #${rankIndex + 1}`;
    top.appendChild(badge);
  }

  const footer = document.createElement("div");
  footer.className = "book-card__footer";

  const isbn = document.createElement("span");
  isbn.className = "book-card__isbn";
  isbn.textContent = `ISBN ${book.isbn}`;

  const borrowBtn = document.createElement("button");
  borrowBtn.type = "button";
  borrowBtn.className = "btn btn--secondary btn--sm";
  borrowBtn.textContent = "Check Out";
  borrowBtn.addEventListener("click", () => {
    prefillCheckout(book.isbn);
  });

  footer.append(isbn, borrowBtn);
  card.append(top, footer);
  return card;
}

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------

function setMobileSidebarOpen(open) {
  const sidebar = $("#sidebar");
  const backdrop = $("#sidebar-backdrop");
  const toggle = $("#nav-toggle");
  sidebar.classList.toggle("is-open", open);
  backdrop.hidden = !open;
  toggle.setAttribute("aria-expanded", String(open));
}

function switchView(viewName) {
  state.activeView = viewName;

  document.querySelectorAll(".view").forEach((section) => {
    const match = section.id === `view-${viewName}`;
    section.hidden = !match;
    section.classList.toggle("is-active", match);
  });

  document.querySelectorAll(".nav-item").forEach((btn) => {
    const match = btn.dataset.view === viewName;
    btn.classList.toggle("is-active", match);
    btn.setAttribute("aria-selected", String(match));
  });

  setMobileSidebarOpen(false);

  if (viewName === "catalogue") {
    loadCatalogueOrSearch();
  } else if (viewName === "dashboard") {
    loadDashboard();
  } else if (viewName === "return") {
    renderSessionQuickPicks();
  }
}

function prefillCheckout(isbn) {
  $("#checkout-isbn").value = isbn;
  setAlert($("#checkout-feedback"), null);
  switchView("checkout");
  $("#checkout-borrower").focus();
}

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------

async function loadDashboard() {
  const featuredEl = $("#dashboard-featured");
  try {
    const data = await api.getBooks(1, 10);
    state.totalBooks = data.total;
    state.totalPages = data.total_pages;

    $("#stat-total-books").textContent = String(data.total);
    $("#stat-total-pages").textContent = String(data.total_pages);

    const featured = data.items.slice(0, 4);
    featuredEl.innerHTML = "";

    if (featured.length === 0) {
      featuredEl.innerHTML = `
        <div class="empty-state empty-state--compact">
          <p>The catalogue is currently empty.</p>
          <span>No books are available to display.</span>
        </div>`;
    } else {
      featured.forEach((book) => {
        const row = document.createElement("div");
        row.className = "featured-item";

        const textWrap = document.createElement("div");
        const title = document.createElement("p");
        title.className = "featured-item__title";
        title.textContent = book.title;

        const meta = document.createElement("div");
        meta.className = "featured-item__meta";
        meta.textContent = `${book.author} · `;
        const isbnSpan = document.createElement("span");
        isbnSpan.className = "mono";
        isbnSpan.textContent = book.isbn;
        meta.appendChild(isbnSpan);

        textWrap.append(title, meta);

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn--secondary btn--sm";
        btn.textContent = "Borrow";
        btn.addEventListener("click", () => prefillCheckout(book.isbn));

        row.append(textWrap, btn);
        featuredEl.appendChild(row);
      });
    }
  } catch (err) {
    featuredEl.innerHTML = "";
    const alert = document.createElement("div");
    alert.className = "alert alert--error";
    alert.textContent = err.message;
    featuredEl.appendChild(alert);
  }

  renderDashboardActivity();
}

function renderDashboardActivity() {
  const activeCount = state.sessionLoans.filter((l) => !l.returned).length;
  $("#stat-session-loans").textContent = String(activeCount);

  const container = $("#dashboard-activity");
  container.innerHTML = "";

  if (state.sessionLoans.length === 0) {
    container.innerHTML = `
      <div class="empty-state empty-state--compact">
        <p>No checkouts recorded in this session yet.</p>
        <span>Check out a book to see its Loan ID and due date here.</span>
      </div>`;
    return;
  }

  state.sessionLoans.slice(0, 5).forEach((loan) => {
    const item = document.createElement("div");
    item.className = "activity-item";

    const info = document.createElement("div");
    const title = document.createElement("div");
    title.className = "activity-item__title";
    title.textContent = loan.book.title;

    const meta = document.createElement("div");
    meta.className = "activity-item__meta";
    meta.textContent = `${loan.borrower_name} · `;
    const idSpan = document.createElement("span");
    idSpan.className = "mono";
    idSpan.textContent = loan.loan_id;
    meta.appendChild(idSpan);
    meta.append(` · ${loan.returned ? "Returned" : `Due ${loan.due_date}`}`);

    info.append(title, meta);

    const action = document.createElement("button");
    action.type = "button";
    action.className = "btn btn--ghost btn--sm";
    action.textContent = loan.returned ? "View" : "Return";
    action.addEventListener("click", () => {
      $("#return-loan-id").value = loan.loan_id;
      switchView("return");
    });

    item.append(info, action);
    container.appendChild(item);
  });
}

// ---------------------------------------------------------------------------
// Catalogue, Search & Pagination
// ---------------------------------------------------------------------------

async function loadCatalogueOrSearch() {
  const requestId = ++state.catalogueRequestId;
  const grid = $("#catalogue-grid");
  const statusEl = $("#catalogue-status");
  const errorEl = $("#catalogue-error");
  const paginationBar = $("#pagination-bar");
  const sizeWrap = $("#pagination-size-wrap");

  setAlert(errorEl, null);
  grid.innerHTML = `<div class="loading-row">Loading books…</div>`;

  const trimmedQuery = state.searchQuery.trim();

  try {
    if (trimmedQuery.length > 0) {
      paginationBar.hidden = true;
      sizeWrap.hidden = true;
      const data = await api.searchBooks(trimmedQuery);
      if (requestId !== state.catalogueRequestId) return;

      statusEl.textContent = `Showing ${data.count} relevance-ranked result${
        data.count === 1 ? "" : "s"
      } for "${data.query}" (top 10 max).`;

      grid.innerHTML = "";
      if (data.results.length === 0) {
        grid.innerHTML = `
          <div class="empty-state" style="grid-column: 1 / -1;">
            <p>No matching books found</p>
            <span>Try another title or author keyword, or clear the search to browse the full catalogue.</span>
          </div>`;
        return;
      }

      data.results.forEach((book, idx) => {
        grid.appendChild(createBookCard(book, idx));
      });
    } else {
      sizeWrap.hidden = false;
      const data = await api.getBooks(state.page, state.pageSize);
      if (requestId !== state.catalogueRequestId) return;

      state.totalBooks = data.total;
      state.totalPages = data.total_pages;

      if (data.total === 0) {
        statusEl.textContent = "0 books in the catalogue.";
        paginationBar.hidden = true;
        grid.innerHTML = `
          <div class="empty-state" style="grid-column: 1 / -1;">
            <p>Catalogue is empty</p>
            <span>No books are currently registered in ShelfSpace.</span>
          </div>`;
        return;
      }

      const startIdx = (data.page - 1) * data.page_size + 1;
      const endIdx = startIdx + data.items.length - 1;
      statusEl.textContent = `Showing ${startIdx}–${endIdx} of ${data.total} books.`;

      grid.innerHTML = "";
      data.items.forEach((book) => {
        grid.appendChild(createBookCard(book, null));
      });

      paginationBar.hidden = false;
      $("#page-indicator").textContent = `Page ${data.page} of ${data.total_pages}`;
      $("#prev-page").disabled = data.page <= 1;
      $("#next-page").disabled = data.page >= data.total_pages;
    }
  } catch (err) {
    if (requestId !== state.catalogueRequestId) return;
    grid.innerHTML = "";
    paginationBar.hidden = true;
    statusEl.textContent = "";
    setAlert(errorEl, err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Checkout & Return
// ---------------------------------------------------------------------------

function upsertSessionLoan(loan) {
  const existingIdx = state.sessionLoans.findIndex((item) => item.loan_id === loan.loan_id);
  if (existingIdx >= 0) {
    state.sessionLoans[existingIdx] = loan;
  } else {
    state.sessionLoans.unshift(loan);
  }
}

function renderSessionQuickPicks() {
  const activeLoans = state.sessionLoans.filter((l) => !l.returned);
  const wrap = $("#return-quick-picks");
  const list = $("#return-quick-list");
  list.innerHTML = "";

  if (activeLoans.length === 0) {
    wrap.hidden = true;
    return;
  }

  wrap.hidden = false;
  activeLoans.forEach((loan) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip-btn";
    chip.textContent = loan.loan_id;
    chip.title = `${loan.book.title} (${loan.borrower_name})`;
    chip.addEventListener("click", () => {
      $("#return-loan-id").value = loan.loan_id;
      setAlert($("#return-feedback"), null);
    });
    list.appendChild(chip);
  });
}

function renderReturnReceipt(loan, badgeText = "Loan Details") {
  $("#return-badge").textContent = badgeText;
  $("#return-book-title").textContent = loan.book.title;
  $("#return-detail-loan-id").textContent = loan.loan_id;
  $("#return-detail-copy-id").textContent = loan.copy_id;
  $("#return-detail-borrower").textContent = loan.borrower_name;
  $("#return-detail-due-date").textContent = loan.due_date;
  $("#return-detail-status").textContent = loan.returned ? "Returned" : "Active (Borrowed)";
  $("#return-receipt").hidden = false;
}

// ---------------------------------------------------------------------------
// Event Wiring
// ---------------------------------------------------------------------------

document.addEventListener("DOMContentLoaded", () => {
  // Navigation
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.querySelectorAll("[data-nav-jump]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.navJump));
  });

  $("#nav-toggle").addEventListener("click", () => setMobileSidebarOpen(true));
  $("#nav-close").addEventListener("click", () => setMobileSidebarOpen(false));
  $("#sidebar-backdrop").addEventListener("click", () => setMobileSidebarOpen(false));

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && $("#sidebar").classList.contains("is-open")) {
      setMobileSidebarOpen(false);
      $("#nav-toggle").focus();
    }
  });

  // Search with 300ms debounce
  let searchTimer = null;
  const searchInput = $("#search-input");
  const clearBtn = $("#search-clear");

  function syncSearchClear() {
    clearBtn.hidden = searchInput.value.length === 0;
  }

  function clearSearch() {
    window.clearTimeout(searchTimer);
    searchInput.value = "";
    state.searchQuery = "";
    state.page = 1;
    syncSearchClear();
    loadCatalogueOrSearch();
  }

  searchInput.addEventListener("input", () => {
    syncSearchClear();
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(() => {
      state.searchQuery = searchInput.value;
      state.page = 1;
      loadCatalogueOrSearch();
    }, 300);
  });

  searchInput.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && searchInput.value.length > 0) {
      event.preventDefault();
      clearSearch();
    }
  });

  $("#search-form").addEventListener("submit", (event) => {
    event.preventDefault();
    window.clearTimeout(searchTimer);
    state.searchQuery = searchInput.value;
    state.page = 1;
    syncSearchClear();
    loadCatalogueOrSearch();
  });

  clearBtn.addEventListener("click", clearSearch);

  // Pagination
  $("#page-size-select").addEventListener("change", (event) => {
    state.pageSize = Number(event.target.value);
    state.page = 1;
    loadCatalogueOrSearch();
  });

  $("#prev-page").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      loadCatalogueOrSearch();
    }
  });

  $("#next-page").addEventListener("click", () => {
    if (state.page < state.totalPages) {
      state.page += 1;
      loadCatalogueOrSearch();
    }
  });

  // Checkout Form
  const checkoutForm = $("#checkout-form");
  const checkoutBtn = $("#checkout-submit");
  const checkoutFeedback = $("#checkout-feedback");

  checkoutForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    setAlert(checkoutFeedback, null);

    const isbn = $("#checkout-isbn").value.trim();
    const borrower = $("#checkout-borrower").value.trim();

    if (!isbn || !borrower) {
      setAlert(checkoutFeedback, "Please enter both an ISBN and a borrower's name.", "error");
      return;
    }

    setButtonLoading(checkoutBtn, true, "Checking out…", "Complete Checkout");
    try {
      const loan = await api.checkout(isbn, borrower);
      state.lastCreatedLoanId = loan.loan_id;
      upsertSessionLoan(loan);

      setAlert(
        checkoutFeedback,
        `Checked out "${loan.book.title}" to ${loan.borrower_name}. Loan ID: ${loan.loan_id}`,
        "success"
      );

      $("#receipt-book-title").textContent = loan.book.title;
      $("#receipt-loan-id").textContent = loan.loan_id;
      $("#receipt-copy-id").textContent = loan.copy_id;
      $("#receipt-borrower").textContent = loan.borrower_name;
      $("#receipt-due-date").textContent = loan.due_date;
      $("#checkout-receipt").hidden = false;

      $("#checkout-borrower").value = "";
      showToast(`Loan ${loan.loan_id} created`, "success");
    } catch (err) {
      setAlert(checkoutFeedback, err.message, "error");
      showToast(err.message, "error");
    } finally {
      setButtonLoading(checkoutBtn, false, "Checking out…", "Complete Checkout");
    }
  });

  $("#checkout-reset").addEventListener("click", () => {
    checkoutForm.reset();
    setAlert(checkoutFeedback, null);
    $("#checkout-receipt").hidden = true;
  });

  $("#receipt-copy-btn").addEventListener("click", async () => {
    if (!state.lastCreatedLoanId) return;
    try {
      await navigator.clipboard.writeText(state.lastCreatedLoanId);
      showToast(`Copied ${state.lastCreatedLoanId}`, "success");
    } catch {
      showToast(`Loan ID: ${state.lastCreatedLoanId}`);
    }
  });

  $("#receipt-return-btn").addEventListener("click", () => {
    if (state.lastCreatedLoanId) {
      $("#return-loan-id").value = state.lastCreatedLoanId;
    }
    switchView("return");
  });

  // Return Form
  const returnForm = $("#return-form");
  const returnBtn = $("#return-submit");
  const lookupBtn = $("#lookup-loan-btn");
  const returnFeedback = $("#return-feedback");

  returnForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    setAlert(returnFeedback, null);

    const loanId = $("#return-loan-id").value.trim();
    if (!loanId) {
      setAlert(returnFeedback, "Please enter a Loan ID.", "error");
      return;
    }

    setButtonLoading(returnBtn, true, "Returning…", "Return Copy");
    lookupBtn.disabled = true;
    try {
      const loan = await api.returnCopy(loanId);
      upsertSessionLoan(loan);
      renderSessionQuickPicks();
      renderReturnReceipt(loan, "Copy Returned");
      setAlert(returnFeedback, loan.message || `Loan '${loan.loan_id}' returned successfully.`, "success");
      showToast(`Loan ${loan.loan_id} returned`, "success");
    } catch (err) {
      setAlert(returnFeedback, err.message, "error");
      showToast(err.message, "error");
    } finally {
      setButtonLoading(returnBtn, false, "Returning…", "Return Copy");
      lookupBtn.disabled = false;
    }
  });

  lookupBtn.addEventListener("click", async () => {
    setAlert(returnFeedback, null);
    const loanId = $("#return-loan-id").value.trim();
    if (!loanId) {
      setAlert(returnFeedback, "Please enter a Loan ID to look up.", "error");
      return;
    }

    lookupBtn.disabled = true;
    returnBtn.disabled = true;
    try {
      const loan = await api.getLoan(loanId);
      renderReturnReceipt(loan, loan.returned ? "Already Returned" : "Active Loan");
      setAlert(
        returnFeedback,
        `Found loan ${loan.loan_id} for "${loan.book.title}".`,
        "info"
      );
    } catch (err) {
      $("#return-receipt").hidden = true;
      setAlert(returnFeedback, err.message, "error");
    } finally {
      lookupBtn.disabled = false;
      returnBtn.disabled = false;
    }
  });

  // Initial load
  loadDashboard();
});
