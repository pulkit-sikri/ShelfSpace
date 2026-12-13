"""
SQLite persistence layer for ShelfSpace.

Provides thread-safe connection and transaction management (including
BEGIN IMMEDIATE support for concurrent checkout safety) along with SQLite-backed
repositories matching the in-memory repository interfaces in store.py.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
import os
from pathlib import Path
import sqlite3
import threading
from typing import Optional

from models import Book, Copy, Loan
from store import DuplicateRecordError, RecordNotFoundError

DEFAULT_DB_FILENAME = "shelfspace.db"


def get_configured_db_path() -> Path:
    """Resolve the SQLite database path from SHELFSPACE_DB_PATH or default."""
    env_path = os.environ.get("SHELFSPACE_DB_PATH", "").strip()
    if env_path:
        return Path(env_path)
    return Path(__file__).resolve().parent.parent / DEFAULT_DB_FILENAME


class SqliteDatabase:
    """
    Manages SQLite connections, schema initialization, and transactions.

    Supports thread-local transaction scopes so multi-step operations (such as
    checkout and return) execute atomically under a single BEGIN IMMEDIATE
    transaction without leaking SQL details into LibraryService.
    """

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        resolved = Path(db_path) if db_path is not None else get_configured_db_path()
        self._db_path = str(resolved)
        self._is_memory = self._db_path == ":memory:"
        self._local = threading.local()
        self._memory_lock = threading.RLock()
        self._memory_conn: Optional[sqlite3.Connection] = None

        if not self._is_memory:
            resolved.parent.mkdir(parents=True, exist_ok=True)

    @property
    def db_path(self) -> str:
        """Return the configured SQLite database path."""
        return self._db_path

    def _open_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            self._db_path,
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 30000;")
        return conn

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Yield either the active thread-local transaction connection or a fresh one."""
        active_conn: Optional[sqlite3.Connection] = getattr(self._local, "conn", None)
        if active_conn is not None:
            yield active_conn
            return

        if self._is_memory:
            with self._memory_lock:
                if self._memory_conn is None:
                    self._memory_conn = self._open_connection()
                yield self._memory_conn
            return

        conn = self._open_connection()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self, immediate: bool = True) -> Iterator[None]:
        """
        Execute repository operations inside an atomic SQLite transaction.

        Args:
            immediate: When True, acquires a write reservation upfront using
                BEGIN IMMEDIATE to prevent concurrent read-then-write races.
        """
        if getattr(self._local, "conn", None) is not None:
            # Already inside an active transaction on this thread
            yield
            return

        begin_sql = "BEGIN IMMEDIATE" if immediate else "BEGIN"

        if self._is_memory:
            with self._memory_lock:
                if self._memory_conn is None:
                    self._memory_conn = self._open_connection()
                self._local.conn = self._memory_conn
                try:
                    self._memory_conn.execute(begin_sql)
                    yield
                    self._memory_conn.execute("COMMIT")
                except Exception:
                    try:
                        self._memory_conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    raise
                finally:
                    self._local.conn = None
            return

        conn = self._open_connection()
        self._local.conn = conn
        try:
            conn.execute(begin_sql)
            yield
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            self._local.conn = None
            conn.close()

    def init_schema(self) -> None:
        """Create tables and indexes idempotently if they do not exist."""
        with self._connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS books (
                    isbn TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    author TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS copies (
                    copy_id TEXT PRIMARY KEY,
                    isbn TEXT NOT NULL,
                    is_available INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1)),
                    FOREIGN KEY (isbn) REFERENCES books(isbn) ON DELETE RESTRICT
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS loans (
                    loan_id TEXT PRIMARY KEY,
                    copy_id TEXT NOT NULL,
                    borrower_name TEXT NOT NULL,
                    due_date TEXT NOT NULL,
                    returned INTEGER NOT NULL DEFAULT 0 CHECK (returned IN (0, 1)),
                    FOREIGN KEY (copy_id) REFERENCES copies(copy_id) ON DELETE RESTRICT
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_copies_isbn ON copies(isbn);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_loans_copy_id ON loans(copy_id);"
            )

    def close(self) -> None:
        """Close any persistent in-memory connection if open."""
        if self._is_memory and self._memory_conn is not None:
            self._memory_conn.close()
            self._memory_conn = None


class SqliteBookRepository:
    """SQLite-backed repository for Book entities, keyed by ISBN."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def add(self, book: Book) -> None:
        """
        Add a new book to the database.

        Raises:
            DuplicateRecordError: If a book with the same ISBN already exists.
        """
        with self._db._connection() as conn:
            try:
                conn.execute(
                    "INSERT INTO books (isbn, title, author) VALUES (?, ?, ?);",
                    (book.isbn, book.title, book.author),
                )
            except sqlite3.IntegrityError as exc:
                if self.get(book.isbn) is not None:
                    raise DuplicateRecordError(
                        f"Book with ISBN '{book.isbn}' already exists."
                    ) from exc
                raise

    def get(self, isbn: str) -> Optional[Book]:
        """Retrieve a book by its ISBN, or None if not found."""
        with self._db._connection() as conn:
            row = conn.execute(
                "SELECT isbn, title, author FROM books WHERE isbn = ?;",
                (isbn,),
            ).fetchone()
        if row is None:
            return None
        return Book(title=row["title"], author=row["author"], isbn=row["isbn"])

    def list_all(self) -> list[Book]:
        """Return a list of all stored books."""
        with self._db._connection() as conn:
            rows = conn.execute(
                "SELECT isbn, title, author FROM books ORDER BY rowid;"
            ).fetchall()
        return [
            Book(title=row["title"], author=row["author"], isbn=row["isbn"])
            for row in rows
        ]


class SqliteCopyRepository:
    """SQLite-backed repository for Copy entities, keyed by copy_id."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def transaction(self, immediate: bool = True):
        """Expose the underlying database transaction context manager."""
        return self._db.transaction(immediate=immediate)

    @staticmethod
    def _row_to_copy(row: sqlite3.Row) -> Copy:
        book = Book(title=row["title"], author=row["author"], isbn=row["isbn"])
        return Copy(
            copy_id=row["copy_id"],
            book=book,
            is_available=bool(row["is_available"]),
        )

    def add(self, copy: Copy) -> None:
        """
        Add a new physical copy to the database.

        Raises:
            DuplicateRecordError: If a copy with the same copy_id already exists.
            sqlite3.IntegrityError: If the referenced book ISBN does not exist.
        """
        with self._db._connection() as conn:
            try:
                conn.execute(
                    "INSERT INTO copies (copy_id, isbn, is_available) VALUES (?, ?, ?);",
                    (copy.copy_id, copy.book.isbn, int(copy.is_available)),
                )
            except sqlite3.IntegrityError as exc:
                if self.get(copy.copy_id) is not None:
                    raise DuplicateRecordError(
                        f"Copy with ID '{copy.copy_id}' already exists."
                    ) from exc
                raise

    def get(self, copy_id: str) -> Optional[Copy]:
        """Retrieve a copy by its copy_id, or None if not found."""
        with self._db._connection() as conn:
            row = conn.execute(
                """
                SELECT c.copy_id, c.is_available, b.isbn, b.title, b.author
                FROM copies c
                JOIN books b ON c.isbn = b.isbn
                WHERE c.copy_id = ?;
                """,
                (copy_id,),
            ).fetchone()
        return self._row_to_copy(row) if row is not None else None

    def get_by_isbn(self, isbn: str) -> list[Copy]:
        """Retrieve all physical copies associated with a particular book ISBN."""
        with self._db._connection() as conn:
            rows = conn.execute(
                """
                SELECT c.copy_id, c.is_available, b.isbn, b.title, b.author
                FROM copies c
                JOIN books b ON c.isbn = b.isbn
                WHERE c.isbn = ?
                ORDER BY c.rowid;
                """,
                (isbn,),
            ).fetchall()
        return [self._row_to_copy(row) for row in rows]

    def list_all(self) -> list[Copy]:
        """Return a list of all stored copies."""
        with self._db._connection() as conn:
            rows = conn.execute(
                """
                SELECT c.copy_id, c.is_available, b.isbn, b.title, b.author
                FROM copies c
                JOIN books b ON c.isbn = b.isbn
                ORDER BY c.rowid;
                """
            ).fetchall()
        return [self._row_to_copy(row) for row in rows]

    def update(self, copy: Copy) -> None:
        """
        Update an existing copy record (e.g. availability status).

        Raises:
            RecordNotFoundError: If the copy does not exist in the database.
        """
        with self._db._connection() as conn:
            cursor = conn.execute(
                "UPDATE copies SET isbn = ?, is_available = ? WHERE copy_id = ?;",
                (copy.book.isbn, int(copy.is_available), copy.copy_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError(
                    f"Copy with ID '{copy.copy_id}' does not exist."
                )


class SqliteLoanRepository:
    """SQLite-backed repository for Loan entities, keyed by loan_id."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _row_to_loan(row: sqlite3.Row) -> Loan:
        book = Book(title=row["title"], author=row["author"], isbn=row["isbn"])
        copy = Copy(
            copy_id=row["copy_id"],
            book=book,
            is_available=bool(row["is_available"]),
        )
        return Loan(
            loan_id=row["loan_id"],
            copy=copy,
            borrower_name=row["borrower_name"],
            due_date=date.fromisoformat(row["due_date"]),
            returned=bool(row["returned"]),
        )

    def add(self, loan: Loan) -> None:
        """
        Add a new loan record.

        Raises:
            DuplicateRecordError: If a loan with the same loan_id already exists.
            sqlite3.IntegrityError: If the referenced copy_id does not exist.
        """
        with self._db._connection() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO loans (loan_id, copy_id, borrower_name, due_date, returned)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (
                        loan.loan_id,
                        loan.copy.copy_id,
                        loan.borrower_name,
                        loan.due_date.isoformat(),
                        int(loan.returned),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                if self.get(loan.loan_id) is not None:
                    raise DuplicateRecordError(
                        f"Loan with ID '{loan.loan_id}' already exists."
                    ) from exc
                raise

    def get(self, loan_id: str) -> Optional[Loan]:
        """Retrieve a loan by its loan_id, or None if not found."""
        with self._db._connection() as conn:
            row = conn.execute(
                """
                SELECT l.loan_id, l.borrower_name, l.due_date, l.returned,
                       c.copy_id, c.is_available,
                       b.isbn, b.title, b.author
                FROM loans l
                JOIN copies c ON l.copy_id = c.copy_id
                JOIN books b ON c.isbn = b.isbn
                WHERE l.loan_id = ?;
                """,
                (loan_id,),
            ).fetchone()
        return self._row_to_loan(row) if row is not None else None

    def list_all(self) -> list[Loan]:
        """Return a list of all stored loans."""
        with self._db._connection() as conn:
            rows = conn.execute(
                """
                SELECT l.loan_id, l.borrower_name, l.due_date, l.returned,
                       c.copy_id, c.is_available,
                       b.isbn, b.title, b.author
                FROM loans l
                JOIN copies c ON l.copy_id = c.copy_id
                JOIN books b ON c.isbn = b.isbn
                ORDER BY l.rowid;
                """
            ).fetchall()
        return [self._row_to_loan(row) for row in rows]

    def update(self, loan: Loan) -> None:
        """
        Update an existing loan record (e.g. marking as returned).

        Raises:
            RecordNotFoundError: If the loan does not exist in the database.
        """
        with self._db._connection() as conn:
            cursor = conn.execute(
                """
                UPDATE loans
                SET copy_id = ?, borrower_name = ?, due_date = ?, returned = ?
                WHERE loan_id = ?;
                """,
                (
                    loan.copy.copy_id,
                    loan.borrower_name,
                    loan.due_date.isoformat(),
                    int(loan.returned),
                    loan.loan_id,
                ),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError(
                    f"Loan with ID '{loan.loan_id}' does not exist."
                )
