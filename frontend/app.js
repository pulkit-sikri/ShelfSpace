/**
 * ShelfSpace Remastered Frontend
 * Modular vanilla JS + Fetch API integrating with the FastAPI backend.
 */

const VIEW_TITLES = {
  dashboard: "Dashboard",
  catalogue: "Book Catalogue",
  search: "Search Books",
  checkout: "Borrow / Checkout",
  return: "Return Books",
  loans: "Loan Management",
  stats: "System Statistics",
  about: "Settings / About",
};

const state = {
  activeView: "dashboard",
  catPage: 1,
  catPageSize: 10,
  catTotalPages: 0,
  catSearchQuery: "",
  catSort: "default",
  catItems: [],
  loans: [],
  loanFilter: "all",
  loanQuery: "",
  selectedBook: null,
  storageBackend: "sqlite",
  maxCacheSize: 100,
  catReqId: 0,
  searchReqId: 0,
};

// ---------------------------------------------------------------------------
// Reusable API Layer
// ---------------------------------------------------------------------------

async function apiRequest(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
  } catch {
    throw new Error("Unable to reach the ShelfSpace server. Verify the backend is running.");
  }

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : null;

  if (!response.ok) {
    let msg = `Request failed (HTTP ${response.status}).`;
    if (data && typeof data.detail === "string") {
      msg = data.detail;
    } else if (data && Array.isArray(data.detail) && data.detail.length > 0) {
      msg = data.detail.map((e) => e.msg || "Invalid input").join("; ");
    }
    const err = new Error(msg);
    err.status = response.status;
    throw err;
  }
  return data;
}

const api = {
  getOverview: () => apiRequest("/overview"),
  getStats: () => apiRequest("/stats"),
  getBooks: (page, size) => apiRequest(`/books?page=${encodeURIComponent(page)}&page_size=${encodeURIComponent(size)}`),
  getBook: (isbn) => apiRequest(`/books/${encodeURIComponent(isbn)}`),
  searchBooks: (q) => apiRequest(`/books/search?q=${encodeURIComponent(q)}`),
  getLoans: () => apiRequest("/loans"),
  getLoan: (loanId) => apiRequest(`/loans/${encodeURIComponent(loanId)}`),
  checkout: (isbn, borrowerName) =>
    apiRequest("/checkout", {
      method: "POST",
      body: JSON.stringify({ isbn, borrower_name: borrowerName }),
    }),
  returnCopy: (loanId) => apiRequest(`/return/${encodeURIComponent(loanId)}`, { method: "POST" }),
};

// ---------------------------------------------------------------------------
// UI Helpers (Toasts, Alerts, Confirm Modal, Book Cards)
// ---------------------------------------------------------------------------

const $ = (sel) => document.querySelector(sel);

function showToast(message, variant = "info") {
  const region = $("#toast-region");
  const toast = document.createElement("div");
  toast.className = `toast toast--${variant}`;
  toast.textContent = message;
  region.appendChild(toast);
  window.setTimeout(() => toast.remove(), 3400);
}

function setAlert(el, message, variant = "error") {
  if (!message) {
    el.hidden = true;
    el.textContent = "";
    el.className = "alert";
    return;
  }
  el.textContent = message;
  el.className = `alert alert--${variant}`;
  el.hidden = false;
}

function setBtnLoading(btn, loading, loadingLabel, idleLabel) {
  btn.disabled = loading;
  const spinner = btn.querySelector(".btn__spinner");
  const label = btn.querySelector(".btn__label");
  if (spinner) spinner.hidden = !loading;
  if (label) label.textContent = loading ? loadingLabel : idleLabel;
}

function loanStatusBadge(loan) {
  if (loan.returned) return { text: "Returned", cls: "badge--success" };
  if (loan.is_overdue) return { text: "Overdue", cls: "badge--error" };
  return { text: "Active", cls: "badge--purple" };
}

function availabilityBadge(book) {
  if (book.available_copies > 0) {
    return { text: `${book.available_copies} / ${book.total_copies} available`, cls: "badge--success" };
  }
  return { text: `Sold out (0 / ${book.total_copies})`, cls: "badge--warn" };
}

function createBookCard(book, rankIndex = null) {
  const card = document.createElement("article");
  card.className = "book-card";
  card.tabIndex = 0;
  card.setAttribute("role", "button");
  card.setAttribute("aria-label", `Inspect ${book.title}`);

  const head = document.createElement("div");
  head.className = "book-card__head";

  const monogram = document.createElement("div");
  monogram.className = "book-monogram";
  monogram.textContent = (book.title || "S").trim().charAt(0).toUpperCase();

  const meta = document.createElement("div");
  meta.className = "book-card__meta";

  const title = document.createElement("h3");
  title.className = "book-card__title";
  title.textContent = book.title;

  const author = document.createElement("p");
  author.className = "book-card__author";
  author.textContent = book.author;

  meta.append(title, author);
  head.append(monogram, meta);

  if (rankIndex !== null) {
    const rank = document.createElement("span");
    rank.className = "badge badge--purple";
    rank.textContent = `#${rankIndex + 1}`;
    head.appendChild(rank);
  }

  const foot = document.createElement("div");
  foot.className = "book-card__foot";

  const isbn = document.createElement("span");
  isbn.className = "book-card__isbn";
  isbn.textContent = `ISBN ${book.isbn}`;

  const avail = availabilityBadge(book);
  const availBadge = document.createElement("span");
  availBadge.className = `badge ${avail.cls}`;
  availBadge.textContent = avail.text;

  foot.append(isbn, availBadge);
  card.append(head, foot);

  const openModal = () => openBookModal(book);
  card.addEventListener("click", openModal);
  card.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      openModal();
    }
  });
  return card;
}

function openBookModal(book) {
  state.selectedBook = book;
  $("#modal-book-monogram").textContent = (book.title || "S").charAt(0).toUpperCase();
  $("#modal-book-title").textContent = book.title;
  $("#modal-book-author").textContent = book.author;
  $("#modal-book-isbn").textContent = book.isbn;
  $("#modal-book-total").textContent = String(book.total_copies);
  $("#modal-book-available").textContent = String(book.available_copies);

  const avail = availabilityBadge(book);
  const badge = $("#modal-book-avail");
  badge.className = `badge ${avail.cls}`;
  badge.textContent = avail.text;

  const borrowBtn = $("#modal-borrow-btn");
  borrowBtn.disabled = book.available_copies <= 0;
  borrowBtn.textContent = book.available_copies > 0 ? "Borrow This Book" : "No Copies Available";

  $("#book-modal").hidden = false;
  borrowBtn.focus();
}

function closeBookModal() {
  $("#book-modal").hidden = true;
}

function confirmDialog(title, message) {
  return new Promise((resolve) => {
    const modal = $("#confirm-modal");
    $("#confirm-title").textContent = title;
    $("#confirm-message").textContent = message;
    modal.hidden = false;

    const cleanup = (result) => {
      modal.hidden = true;
      $("#confirm-ok-btn").removeEventListener("click", onOk);
      document.querySelectorAll("[data-confirm-cancel]").forEach((el) =>
        el.removeEventListener("click", onCancel)
      );
      resolve(result);
    };
    const onOk = () => cleanup(true);
    const onCancel = () => cleanup(false);

    $("#confirm-ok-btn").addEventListener("click", onOk);
    document.querySelectorAll("[data-confirm-cancel]").forEach((el) =>
      el.addEventListener("click", onCancel)
    );
    $("#confirm-ok-btn").focus();
  });
}

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------

function setMobileDrawer(open) {
  $("#sidebar").classList.toggle("is-open", open);
  $("#sidebar-backdrop").hidden = !open;
  $("#mobile-menu-btn").setAttribute("aria-expanded", String(open));
}

function switchView(viewName) {
  state.activeView = viewName;
  $("#topbar-title").textContent = VIEW_TITLES[viewName] || "ShelfSpace";

  document.querySelectorAll(".view").forEach((el) => {
    const active = el.id === `view-${viewName}`;
    el.hidden = !active;
    el.classList.toggle("is-active", active);
  });

  document.querySelectorAll(".nav-item[data-nav]").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.nav === viewName);
  });

  setMobileDrawer(false);

  if (viewName === "dashboard") loadDashboard();
  else if (viewName === "catalogue") loadCatalogue();
  else if (viewName === "search") $("#dedicated-search-input").focus();
  else if (viewName === "checkout") loadCheckoutBookSelect();
  else if (viewName === "return") loadReturnActiveLoans();
  else if (viewName === "loans") loadLoansManagement();
  else if (viewName === "stats") loadSystemStats();
  else if (viewName === "about") loadAboutInfo();
}

// ---------------------------------------------------------------------------
// Dashboard & Topbar
// ---------------------------------------------------------------------------

async function refreshGlobalHeader() {
  try {
    const overview = await api.getOverview();
    state.storageBackend = overview.storage_backend;
    $("#topbar-active-loans").textContent = `${overview.active_loans} active`;
    $("#topbar-storage-mode").textContent =
      overview.storage_backend === "sqlite" ? "SQLite" : overview.storage_backend.toUpperCase();
    return overview;
  } catch {
    return null;
  }
}

async function loadDashboard() {
  const [overview, loansData, stats] = await Promise.allSettled([
    refreshGlobalHeader(),
    api.getLoans(),
    api.getStats(),
  ]);

  if (overview.status === "fulfilled" && overview.value) {
    const o = overview.value;
    $("#dash-total-books").textContent = String(o.total_books);
    $("#dash-total-copies").textContent = String(o.total_copies);
    $("#dash-available-copies").textContent = String(o.available_copies);
    $("#dash-active-loans").textContent = String(o.active_loans);
    $("#dash-overdue-loans").textContent = String(o.overdue_loans);
  }

  const actList = $("#dash-activity-list");
  actList.innerHTML = "";
  if (loansData.status === "fulfilled") {
    const items = loansData.value.items.slice(0, 5);
    if (items.length === 0) {
      actList.innerHTML = `<div class="empty-state"><p>No lending activity yet</p><span>Check out a book to create the first loan record.</span></div>`;
    } else {
      items.forEach((loan) => {
        const row = document.createElement("div");
        row.className = "activity-row";

        const left = document.createElement("div");
        const title = document.createElement("div");
        title.className = "activity-row__title";
        title.textContent = loan.book.title;
        const meta = document.createElement("div");
        meta.className = "activity-row__meta";
        meta.textContent = `${loan.borrower_name} · Due ${loan.due_date}`;
        left.append(title, meta);

        const st = loanStatusBadge(loan);
        const badge = document.createElement("span");
        badge.className = `badge ${st.cls}`;
        badge.textContent = st.text;

        row.append(left, badge);
        actList.appendChild(row);
      });
    }
  } else {
    actList.innerHTML = `<div class="alert alert--error">Unable to load lending activity.</div>`;
  }

  if (stats.status === "fulfilled") {
    renderDashboardCache(stats.value);
    setAlert($("#dash-cache-error"), null);
  } else {
    setAlert($("#dash-cache-error"), "Failed to load cache statistics.", "error");
  }
}

function renderDashboardCache(s) {
  state.maxCacheSize = s.max_cache_size;
  const hitPct = (s.hit_rate * 100).toFixed(1);
  const occPct = s.max_cache_size > 0 ? Math.min(100, (s.cache_size / s.max_cache_size) * 100) : 0;

  $("#dash-cache-hits").textContent = String(s.cache_hits);
  $("#dash-cache-misses").textContent = String(s.cache_misses);
  $("#dash-cache-rate").textContent = `${hitPct}%`;
  $("#dash-cache-occ").textContent = `${s.cache_size} / ${s.max_cache_size}`;
  $("#dash-bar-rate-label").textContent = `${hitPct}%`;
  $("#dash-bar-rate").style.width = `${hitPct}%`;
  $("#dash-bar-occ-label").textContent = `${s.cache_size} / ${s.max_cache_size}`;
  $("#dash-bar-occ").style.width = `${occPct}%`;
}

// ---------------------------------------------------------------------------
// Book Catalogue & Dedicated Search
// ---------------------------------------------------------------------------

function sortBooks(items, mode) {
  const copy = [...items];
  if (mode === "title-asc") return copy.sort((a, b) => a.title.localeCompare(b.title));
  if (mode === "title-desc") return copy.sort((a, b) => b.title.localeCompare(a.title));
  if (mode === "author-asc") return copy.sort((a, b) => a.author.localeCompare(b.author));
  if (mode === "availability") return copy.sort((a, b) => b.available_copies - a.available_copies);
  return copy;
}

function renderCatalogueItems() {
  const grid = $("#cat-grid");
  const sorted = sortBooks(state.catItems, state.catSort);
  grid.innerHTML = "";
  if (sorted.length === 0) {
    grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p>No books found</p><span>Try another query or clear the filter.</span></div>`;
    return;
  }
  const showRank = state.catSearchQuery.trim().length > 0 && state.catSort === "default";
  sorted.forEach((book, idx) => grid.appendChild(createBookCard(book, showRank ? idx : null)));
}

async function loadCatalogue() {
  const reqId = ++state.catReqId;
  const grid = $("#cat-grid");
  const statusEl = $("#cat-status");
  const errorEl = $("#cat-error");
  const pagBar = $("#cat-pagination");

  setAlert(errorEl, null);
  grid.innerHTML = `<div class="skeleton-list" style="grid-column:1/-1;"><div class="skeleton-row"></div><div class="skeleton-row"></div></div>`;

  const q = state.catSearchQuery.trim();
  try {
    if (q.length > 0) {
      pagBar.hidden = true;
      $("#cat-size-select").hidden = true;
      $("#cat-size-label").hidden = true;
      const data = await api.searchBooks(q);
      if (reqId !== state.catReqId) return;
      state.catItems = data.results;
      statusEl.textContent = `Showing ${data.count} relevance-ranked result${data.count === 1 ? "" : "s"} for "${data.query}".`;
      renderCatalogueItems();
    } else {
      $("#cat-size-select").hidden = false;
      $("#cat-size-label").hidden = false;
      const data = await api.getBooks(state.catPage, state.catPageSize);
      if (reqId !== state.catReqId) return;
      state.catItems = data.items;
      state.catTotalPages = data.total_pages;

      if (data.total === 0) {
        statusEl.textContent = "0 books in catalogue.";
        pagBar.hidden = true;
        renderCatalogueItems();
        return;
      }

      const start = (data.page - 1) * data.page_size + 1;
      const end = start + data.items.length - 1;
      statusEl.textContent = `Showing ${start}–${end} of ${data.total} books.`;
      renderCatalogueItems();

      pagBar.hidden = false;
      $("#cat-page-info").textContent = `Page ${data.page} of ${data.total_pages}`;
      $("#cat-prev").disabled = data.page <= 1;
      $("#cat-next").disabled = data.page >= data.total_pages;
    }
  } catch (err) {
    if (reqId !== state.catReqId) return;
    grid.innerHTML = "";
    pagBar.hidden = true;
    setAlert(errorEl, err.message, "error");
  }
}

async function runDedicatedSearch(rawQuery) {
  const reqId = ++state.searchReqId;
  const q = rawQuery.trim();
  const grid = $("#search-results");
  const statusEl = $("#search-status");
  const errorEl = $("#search-error");

  setAlert(errorEl, null);
  if (!q) {
    statusEl.textContent = "";
    grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p>Start typing to search the catalogue</p><span>Results are ranked by the backend and cached in the LRU search cache.</span></div>`;
    return;
  }

  grid.innerHTML = `<div class="skeleton-list" style="grid-column:1/-1;"><div class="skeleton-row"></div><div class="skeleton-row"></div></div>`;
  try {
    const data = await api.searchBooks(q);
    if (reqId !== state.searchReqId) return;
    statusEl.textContent = `Found ${data.count} result${data.count === 1 ? "" : "s"} for "${data.query}" (ordered by backend relevance).`;
    grid.innerHTML = "";
    if (data.results.length === 0) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p>No matching books found</p><span>Try a broader title or author keyword.</span></div>`;
      return;
    }
    data.results.forEach((book, idx) => grid.appendChild(createBookCard(book, idx)));
  } catch (err) {
    if (reqId !== state.searchReqId) return;
    grid.innerHTML = "";
    setAlert(errorEl, err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Checkout & Return
// ---------------------------------------------------------------------------

async function loadCheckoutBookSelect() {
  const select = $("#checkout-book-select");
  try {
    const data = await api.getBooks(1, 100);
    const currentIsbn = $("#checkout-isbn").value.trim();
    select.innerHTML = `<option value="">Choose a book to pre-fill ISBN…</option>`;
    data.items.forEach((b) => {
      const opt = document.createElement("option");
      opt.value = b.isbn;
      opt.textContent = `${b.title} — ${b.author} (${b.available_copies}/${b.total_copies} avail)`;
      select.appendChild(opt);
    });
    if (currentIsbn) {
      select.value = currentIsbn;
      await previewCheckoutBook(currentIsbn);
    }
  } catch {
    // Non-fatal: user can still enter ISBN manually
  }
}

async function previewCheckoutBook(isbn) {
  const box = $("#checkout-book-preview");
  const clean = isbn.trim();
  if (!clean) {
    box.hidden = true;
    return;
  }
  try {
    const book = await api.getBook(clean);
    $("#preview-title").textContent = book.title;
    $("#preview-author").textContent = book.author;
    const avail = availabilityBadge(book);
    const badge = $("#preview-avail");
    badge.className = `badge ${avail.cls}`;
    badge.textContent = avail.text;
    box.hidden = false;
  } catch {
    box.hidden = true;
  }
}

async function loadReturnActiveLoans() {
  const container = $("#return-active-list");
  container.innerHTML = `<span class="muted-note">Loading active loans…</span>`;
  try {
    const data = await api.getLoans();
    const active = data.items.filter((l) => !l.returned);
    container.innerHTML = "";
    if (active.length === 0) {
      container.innerHTML = `<span class="muted-note">No active loans currently checked out.</span>`;
      return;
    }
    active.slice(0, 12).forEach((loan) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pill-btn mono";
      btn.textContent = `${loan.loan_id} (${loan.borrower_name})`;
      btn.addEventListener("click", () => {
        $("#return-loan-id").value = loan.loan_id;
        setAlert($("#return-feedback"), null);
      });
      container.appendChild(btn);
    });
  } catch {
    container.innerHTML = `<span class="muted-note">Unable to load active loans.</span>`;
  }
}

function renderReturnDetail(loan, badgeLabel, badgeClass) {
  const badge = $("#return-detail-badge");
  badge.textContent = badgeLabel;
  badge.className = `badge ${badgeClass}`;
  $("#return-detail-title").textContent = loan.book.title;
  $("#return-detail-id").textContent = loan.loan_id;
  $("#return-detail-copy").textContent = loan.copy_id;
  $("#return-detail-borrower").textContent = loan.borrower_name;
  $("#return-detail-due").textContent = loan.due_date;
  $("#return-detail-status").textContent = loan.returned
    ? "Returned"
    : loan.is_overdue
    ? "Overdue"
    : "Active";
  $("#return-detail").hidden = false;
}

// ---------------------------------------------------------------------------
// Loan Management & System Statistics
// ---------------------------------------------------------------------------

async function loadLoansManagement() {
  setAlert($("#loans-error"), null);
  try {
    const data = await api.getLoans();
    state.loans = data.items;
    renderLoansTable();
  } catch (err) {
    setAlert($("#loans-error"), err.message, "error");
  }
}

function renderLoansTable() {
  const tbody = $("#loans-tbody");
  const empty = $("#loans-empty");
  const q = state.loanQuery.trim().toLowerCase();

  const filtered = state.loans.filter((loan) => {
    if (state.loanFilter === "active" && (loan.returned || loan.is_overdue)) return false;
    if (state.loanFilter === "overdue" && (loan.returned || !loan.is_overdue)) return false;
    if (state.loanFilter === "returned" && !loan.returned) return false;
    if (q) {
      const hay = `${loan.loan_id} ${loan.borrower_name} ${loan.book.title}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  tbody.innerHTML = "";
  empty.hidden = filtered.length > 0;

  filtered.forEach((loan) => {
    const tr = document.createElement("tr");
    const st = loanStatusBadge(loan);

    tr.innerHTML = `
      <td class="mono"></td>
      <td></td>
      <td></td>
      <td class="mono"></td>
      <td><span class="badge ${st.cls}">${st.text}</span></td>
      <td class="text-right"></td>
    `;
    const cells = tr.querySelectorAll("td");
    cells[0].textContent = loan.loan_id;
    cells[1].textContent = loan.book.title;
    cells[2].textContent = loan.borrower_name;
    cells[3].textContent = loan.due_date;

    const actionsCell = cells[5];
    if (!loan.returned) {
      const retBtn = document.createElement("button");
      retBtn.type = "button";
      retBtn.className = "btn btn--secondary btn--sm";
      retBtn.textContent = "Return";
      retBtn.addEventListener("click", async () => {
        const ok = await confirmDialog(
          "Confirm Book Return",
          `Return "${loan.book.title}" borrowed by ${loan.borrower_name} (${loan.loan_id})?`
        );
        if (!ok) return;
        try {
          await api.returnCopy(loan.loan_id);
          showToast(`Loan ${loan.loan_id} returned`, "success");
          await Promise.all([loadLoansManagement(), refreshGlobalHeader()]);
        } catch (err) {
          showToast(err.message, "error");
        }
      });
      actionsCell.appendChild(retBtn);
    } else {
      const viewBtn = document.createElement("button");
      viewBtn.type = "button";
      viewBtn.className = "btn btn--ghost btn--sm";
      viewBtn.textContent = "Inspect";
      viewBtn.addEventListener("click", () => {
        $("#return-loan-id").value = loan.loan_id;
        renderReturnDetail(loan, "Returned", "badge--success");
        switchView("return");
      });
      actionsCell.appendChild(viewBtn);
    }

    tbody.appendChild(tr);
  });
}

async function loadSystemStats() {
  const [overviewRes, statsRes] = await Promise.allSettled([api.getOverview(), api.getStats()]);
  if (overviewRes.status === "fulfilled") {
    const o = overviewRes.value;
    $("#sys-total-books").textContent = String(o.total_books);
    $("#sys-total-copies").textContent = String(o.total_copies);
    $("#sys-avail-copies").textContent = String(o.available_copies);
    $("#sys-unavail-copies").textContent = String(o.unavailable_copies);
    $("#sys-active-loans").textContent = String(o.active_loans);
    $("#sys-returned-loans").textContent = String(o.returned_loans);
    $("#sys-overdue-loans").textContent = String(o.overdue_loans);
    $("#sys-storage").textContent = o.storage_backend.toUpperCase();

    const availPct = o.total_copies > 0 ? Math.round((o.available_copies / o.total_copies) * 100) : 0;
    $("#sys-avail-pct").textContent = `${availPct}%`;
    $("#sys-avail-bar").style.width = `${availPct}%`;

    const totalLoans = o.active_loans + o.returned_loans;
    const retPct = totalLoans > 0 ? Math.round((o.returned_loans / totalLoans) * 100) : 0;
    $("#sys-return-pct").textContent = `${retPct}%`;
    $("#sys-return-bar").style.width = `${retPct}%`;
  }
  if (statsRes.status === "fulfilled") {
    const s = statsRes.value;
    const pct = (s.hit_rate * 100).toFixed(1);
    $("#sys-cache-hits").textContent = String(s.cache_hits);
    $("#sys-cache-misses").textContent = String(s.cache_misses);
    $("#sys-cache-rate").textContent = `${pct}%`;
    $("#sys-cache-occ").textContent = `${s.cache_size} / ${s.max_cache_size}`;
    $("#sys-cache-rate-label").textContent = `${pct}%`;
    $("#sys-cache-bar").style.width = `${pct}%`;
  }
}

async function loadAboutInfo() {
  const [ov, st] = await Promise.allSettled([api.getOverview(), api.getStats()]);
  if (ov.status === "fulfilled") {
    $("#about-storage-mode").textContent = ov.value.storage_backend;
  }
  if (st.status === "fulfilled") {
    $("#about-cache-cap").textContent = `${st.value.max_cache_size} queries`;
  }
}

// ---------------------------------------------------------------------------
// Event Wiring
// ---------------------------------------------------------------------------

document.addEventListener("DOMContentLoaded", () => {
  // Navigation
  document.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.nav));
  });

  $("#sidebar-collapse-btn").addEventListener("click", () => {
    const collapsed = $("#app-shell").classList.toggle("is-collapsed");
    $("#sidebar-collapse-btn").setAttribute("aria-expanded", String(!collapsed));
  });

  $("#mobile-menu-btn").addEventListener("click", () => setMobileDrawer(true));
  $("#sidebar-mobile-close").addEventListener("click", () => setMobileDrawer(false));
  $("#sidebar-backdrop").addEventListener("click", () => setMobileDrawer(false));

  $("#topbar-search-shortcut").addEventListener("click", () => switchView("search"));

  // Global keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!$("#book-modal").hidden) closeBookModal();
      else if ($("#sidebar").classList.contains("is-open")) setMobileDrawer(false);
    } else if (
      e.key === "/" &&
      !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName || "")
    ) {
      e.preventDefault();
      switchView("search");
    }
  });

  // Modal close handlers
  document.querySelectorAll("[data-modal-close]").forEach((el) =>
    el.addEventListener("click", closeBookModal)
  );
  $("#modal-borrow-btn").addEventListener("click", () => {
    if (!state.selectedBook) return;
    const isbn = state.selectedBook.isbn;
    closeBookModal();
    $("#checkout-isbn").value = isbn;
    setAlert($("#checkout-feedback"), null);
    switchView("checkout");
    $("#checkout-borrower").focus();
  });

  // Dashboard
  $("#dash-refresh-stats").addEventListener("click", async () => {
    await loadDashboard();
    showToast("Dashboard metrics refreshed", "info");
  });

  // Catalogue
  let catTimer = null;
  const catInput = $("#cat-search-input");
  const catClear = $("#cat-search-clear");

  catInput.addEventListener("input", () => {
    catClear.hidden = catInput.value.length === 0;
    window.clearTimeout(catTimer);
    catTimer = window.setTimeout(() => {
      state.catSearchQuery = catInput.value;
      state.catPage = 1;
      loadCatalogue();
    }, 300);
  });

  $("#cat-search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    window.clearTimeout(catTimer);
    state.catSearchQuery = catInput.value;
    state.catPage = 1;
    loadCatalogue();
  });

  catClear.addEventListener("click", () => {
    catInput.value = "";
    catClear.hidden = true;
    state.catSearchQuery = "";
    state.catPage = 1;
    loadCatalogue();
  });

  $("#cat-sort-select").addEventListener("change", (e) => {
    state.catSort = e.target.value;
    renderCatalogueItems();
  });

  $("#cat-size-select").addEventListener("change", (e) => {
    state.catPageSize = Number(e.target.value);
    state.catPage = 1;
    loadCatalogue();
  });

  $("#cat-prev").addEventListener("click", () => {
    if (state.catPage > 1) {
      state.catPage -= 1;
      loadCatalogue();
    }
  });

  $("#cat-next").addEventListener("click", () => {
    if (state.catPage < state.catTotalPages) {
      state.catPage += 1;
      loadCatalogue();
    }
  });

  $("#cat-refresh-btn").addEventListener("click", loadCatalogue);

  // Dedicated Search
  let dedTimer = null;
  const dedInput = $("#dedicated-search-input");
  const dedClear = $("#dedicated-search-clear");

  dedInput.addEventListener("input", () => {
    dedClear.hidden = dedInput.value.length === 0;
    window.clearTimeout(dedTimer);
    dedTimer = window.setTimeout(() => runDedicatedSearch(dedInput.value), 300);
  });

  $("#dedicated-search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    window.clearTimeout(dedTimer);
    runDedicatedSearch(dedInput.value);
  });

  dedClear.addEventListener("click", () => {
    dedInput.value = "";
    dedClear.hidden = true;
    runDedicatedSearch("");
  });

  document.querySelectorAll("[data-query]").forEach((btn) => {
    btn.addEventListener("click", () => {
      dedInput.value = btn.dataset.query;
      dedClear.hidden = false;
      runDedicatedSearch(dedInput.value);
    });
  });

  // Checkout
  $("#checkout-book-select").addEventListener("change", (e) => {
    $("#checkout-isbn").value = e.target.value;
    previewCheckoutBook(e.target.value);
    setAlert($("#checkout-feedback"), null);
  });

  $("#checkout-isbn").addEventListener("blur", (e) => previewCheckoutBook(e.target.value));

  $("#checkout-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const feedback = $("#checkout-feedback");
    const submitBtn = $("#checkout-submit");
    setAlert(feedback, null);

    const isbn = $("#checkout-isbn").value.trim();
    const borrower = $("#checkout-borrower").value.trim();
    if (!isbn || !borrower) {
      setAlert(feedback, "Please enter both a book ISBN and a borrower's name.", "error");
      return;
    }

    setBtnLoading(submitBtn, true, "Checking out…", "Confirm Checkout");
    try {
      const loan = await api.checkout(isbn, borrower);
      setAlert(feedback, `Checked out "${loan.book.title}" to ${loan.borrower_name}.`, "success");
      $("#receipt-title").textContent = loan.book.title;
      $("#receipt-loan-id").textContent = loan.loan_id;
      $("#receipt-copy-id").textContent = loan.copy_id;
      $("#receipt-borrower").textContent = loan.borrower_name;
      $("#receipt-due-date").textContent = loan.due_date;
      $("#checkout-receipt").hidden = false;
      $("#checkout-borrower").value = "";
      showToast(`Loan ${loan.loan_id} created`, "success");
      await Promise.all([refreshGlobalHeader(), previewCheckoutBook(isbn)]);
    } catch (err) {
      setAlert(feedback, err.message, "error");
      showToast(err.message, "error");
    } finally {
      setBtnLoading(submitBtn, false, "Checking out…", "Confirm Checkout");
    }
  });

  $("#checkout-reset").addEventListener("click", () => {
    $("#checkout-form").reset();
    $("#checkout-book-preview").hidden = true;
    $("#checkout-receipt").hidden = true;
    setAlert($("#checkout-feedback"), null);
  });

  $("#receipt-copy-btn").addEventListener("click", async () => {
    const id = $("#receipt-loan-id").textContent;
    if (!id) return;
    try {
      await navigator.clipboard.writeText(id);
      showToast(`Copied ${id}`, "success");
    } catch {
      showToast(`Loan ID: ${id}`, "info");
    }
  });

  $("#receipt-to-return-btn").addEventListener("click", () => {
    $("#return-loan-id").value = $("#receipt-loan-id").textContent;
    switchView("return");
  });

  // Return
  $("#return-refresh-active").addEventListener("click", loadReturnActiveLoans);

  $("#return-lookup-btn").addEventListener("click", async () => {
    const feedback = $("#return-feedback");
    setAlert(feedback, null);
    const id = $("#return-loan-id").value.trim();
    if (!id) {
      setAlert(feedback, "Please enter a Loan ID to look up.", "error");
      return;
    }
    try {
      const loan = await api.getLoan(id);
      const st = loanStatusBadge(loan);
      renderReturnDetail(loan, st.text, st.cls);
      if (loan.returned) {
        setAlert(feedback, `Loan ${loan.loan_id} has already been returned.`, "info");
      }
    } catch (err) {
      $("#return-detail").hidden = true;
      setAlert(feedback, err.message, "error");
    }
  });

  $("#return-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const feedback = $("#return-feedback");
    const submitBtn = $("#return-submit");
    setAlert(feedback, null);

    const id = $("#return-loan-id").value.trim();
    if (!id) {
      setAlert(feedback, "Please enter a Loan ID.", "error");
      return;
    }

    setBtnLoading(submitBtn, true, "Returning…", "Confirm Return");
    try {
      // Prevent submitting already-returned loans cleanly
      const existing = await api.getLoan(id);
      if (existing.returned) {
        renderReturnDetail(existing, "Already Returned", "badge--warn");
        setAlert(feedback, `Loan ${existing.loan_id} is already returned.`, "error");
        showToast("Loan already returned", "warning");
        return;
      }

      const returned = await api.returnCopy(id);
      renderReturnDetail(returned, "Returned", "badge--success");
      setAlert(feedback, returned.message || `Loan ${returned.loan_id} returned.`, "success");
      showToast(`Loan ${returned.loan_id} returned`, "success");
      await Promise.all([loadReturnActiveLoans(), refreshGlobalHeader()]);
    } catch (err) {
      setAlert(feedback, err.message, "error");
      showToast(err.message, "error");
    } finally {
      setBtnLoading(submitBtn, false, "Returning…", "Confirm Return");
    }
  });

  // Loan Management
  $("#loans-refresh-btn").addEventListener("click", loadLoansManagement);
  $("#loans-filter-input").addEventListener("input", (e) => {
    state.loanQuery = e.target.value;
    renderLoansTable();
  });
  document.querySelectorAll("[data-loan-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.loanFilter = btn.dataset.loanFilter;
      document.querySelectorAll("[data-loan-filter]").forEach((b) =>
        b.classList.toggle("is-active", b === btn)
      );
      renderLoansTable();
    });
  });

  // System Statistics
  $("#sysstats-refresh-btn").addEventListener("click", async () => {
    await loadSystemStats();
    showToast("System statistics refreshed", "info");
  });

  // Initial load
  loadDashboard();
});
