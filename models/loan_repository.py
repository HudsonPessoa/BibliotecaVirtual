from contextlib import contextmanager
import sqlite3
from pathlib import Path


class LoanRequestError(Exception):
    pass


class BookNotFoundError(LoanRequestError):
    pass


class BookUnavailableError(LoanRequestError):
    pass


class ActiveLoanRequestError(LoanRequestError):
    pass


class LoanRequestNotFoundError(LoanRequestError):
    pass


class InvalidLoanRequestTransitionError(LoanRequestError):
    pass


class LoanRepository:
    REQUEST_SELECT = """
        SELECT request.id, request.book_id, request.user_id, request.status,
               request.requested_at, request.updated_at,
               book.title AS book_title, book.author AS book_author,
               reader.name AS user_name, reader.email AS user_email
        FROM loan_requests AS request
        JOIN books AS book ON book.id = request.book_id
        JOIN users AS reader ON reader.id = request.user_id
    """

    def __init__(self, database_path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self):
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS loan_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    status TEXT NOT NULL
                        CHECK (status IN ('pending', 'approved', 'rejected', 'returned', 'cancelled')),
                    requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            table_schema = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'loan_requests'"
            ).fetchone()["sql"]
            if "'cancelled'" not in table_schema:
                connection.execute(
                    "DROP INDEX IF EXISTS one_active_loan_request_per_book"
                )
                connection.execute(
                    "ALTER TABLE loan_requests RENAME TO loan_requests_previous"
                )
                connection.execute(
                    """
                    CREATE TABLE loan_requests (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        status TEXT NOT NULL
                            CHECK (status IN ('pending', 'approved', 'rejected', 'returned', 'cancelled')),
                        requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO loan_requests
                        (id, book_id, user_id, status, requested_at, updated_at)
                    SELECT id, book_id, user_id, status, requested_at, updated_at
                    FROM loan_requests_previous
                    """
                )
                connection.execute("DROP TABLE loan_requests_previous")
            connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_loan_request_per_book
                ON loan_requests(book_id)
                WHERE status IN ('pending', 'approved')
                """
            )

    def request_book(self, book_id, user_id):
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            book = connection.execute(
                "SELECT status FROM books WHERE id = ?", (book_id,)
            ).fetchone()
            if book is None:
                raise BookNotFoundError
            if book["status"] != "available":
                raise BookUnavailableError

            active_request = connection.execute(
                """
                SELECT id FROM loan_requests
                WHERE book_id = ? AND status IN ('pending', 'approved')
                """,
                (book_id,),
            ).fetchone()
            if active_request is not None:
                raise ActiveLoanRequestError

            cursor = connection.execute(
                """
                INSERT INTO loan_requests (book_id, user_id, status)
                VALUES (?, ?, 'pending')
                """,
                (book_id, user_id),
            )
            return self._get_request(connection, cursor.lastrowid)

    def list_for_user(self, user_id):
        with self._connect() as connection:
            rows = connection.execute(
                self.REQUEST_SELECT
                + " WHERE request.user_id = ? ORDER BY request.requested_at DESC, request.id DESC",
                (user_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_all(self):
        with self._connect() as connection:
            rows = connection.execute(
                self.REQUEST_SELECT
                + " ORDER BY request.requested_at DESC, request.id DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_history_for_user(self, user_id):
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM loan_requests
                WHERE user_id = ? AND status IN ('rejected', 'returned', 'cancelled')
                """,
                (user_id,),
            )
        return cursor.rowcount

    def update_status(self, request_id, status, user_id=None):
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            loan_request = connection.execute(
                "SELECT book_id, user_id, status FROM loan_requests WHERE id = ?",
                (request_id,),
            ).fetchone()
            if loan_request is None or (
                user_id is not None and loan_request["user_id"] != user_id
            ):
                raise LoanRequestNotFoundError

            current_status = loan_request["status"]
            book_id = loan_request["book_id"]
            if status == "approved" and current_status == "pending":
                book = connection.execute(
                    "SELECT status FROM books WHERE id = ?", (book_id,)
                ).fetchone()
                if book is None or book["status"] != "available":
                    raise BookUnavailableError
                connection.execute(
                    "UPDATE books SET status = 'borrowed' WHERE id = ?",
                    (book_id,),
                )
            elif status == "rejected" and current_status == "pending":
                pass
            elif status == "cancelled" and current_status == "pending":
                pass
            elif status == "returned" and current_status == "approved":
                connection.execute(
                    "UPDATE books SET status = 'available' WHERE id = ?",
                    (book_id,),
                )
            else:
                raise InvalidLoanRequestTransitionError

            connection.execute(
                """
                UPDATE loan_requests
                SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (status, request_id),
            )
            return self._get_request(connection, request_id)

    def active_status_for_book(self, book_id):
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT status FROM loan_requests
                WHERE book_id = ? AND status IN ('pending', 'approved')
                """,
                (book_id,),
            ).fetchone()
        return row["status"] if row else None

    def pending_book_ids(self):
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT book_id FROM loan_requests WHERE status = 'pending'"
            ).fetchall()
        return {row["book_id"] for row in rows}

    @classmethod
    def _get_request(cls, connection, request_id):
        row = connection.execute(
            cls.REQUEST_SELECT + " WHERE request.id = ?", (request_id,)
        ).fetchone()
        return dict(row)
