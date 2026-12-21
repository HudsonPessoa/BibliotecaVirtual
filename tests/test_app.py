import json
import os
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from models.book_repository import BookRepository
from models.loan_repository import LoanRepository
from models.user_repository import UserRepository


class FlaskAppTests(unittest.TestCase):
    ADMIN_EMAIL = "admin@example.com"
    ADMIN_PASSWORD = "StrongTestAdmin#8392"

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        app = create_app(
            Path(self.temp_dir.name) / "books.db",
            admin_email=self.ADMIN_EMAIL,
            admin_password=self.ADMIN_PASSWORD,
        )
        app.config["TESTING"] = True
        self.app = app
        self.client = app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def csrf_token(self, path, client=None):
        client = client or self.client
        response = client.get(path)
        match = re.search(
            r'(?:name="csrf_token" value|name="csrf-token" content)="([^"]+)"',
            response.get_data(as_text=True),
        )
        response.close()
        self.assertIsNotNone(match)
        return match.group(1)

    def login(self, email, password, client=None):
        client = client or self.client
        return client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token("/login", client),
                "email": email,
                "password": password,
            },
            follow_redirects=True,
        )

    def register_user(
        self, email="leitor@example.com", password="SenhaLeitor#2026", client=None
    ):
        client = client or self.client
        return client.post(
            "/register",
            data={
                "csrf_token": self.csrf_token("/register", client),
                "name": "Leitor de Teste",
                "email": email,
                "password": password,
                "password_confirmation": password,
            },
        )

    def test_homepage_and_static_assets_are_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")
        response.close()

        login_page = self.client.get("/login")
        self.assertEqual(login_page.status_code, 200)
        self.assertIn(b"Criar conta", login_page.data)
        login_page.close()

        for asset in ("/estilos.css", "/aplicacao.js", "/auth.css"):
            response = self.client.get(asset)
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_application_requires_admin_bootstrap_credentials(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(ValueError, "BIBLIOTECA_ADMIN_EMAIL"):
                    create_app(Path(temp_dir) / "books.db")

    def test_existing_loan_database_migrates_to_support_cancellation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "books.db"
            BookRepository(database_path)
            users = UserRepository(database_path)
            user_id = users.create_user("Leitor legado", "legacy@example.com", "hash")
            connection = sqlite3.connect(database_path)
            try:
                with connection:
                    connection.execute(
                        """
                        CREATE TABLE loan_requests (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                            status TEXT NOT NULL
                                CHECK (status IN ('pending', 'approved', 'rejected', 'returned')),
                            requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                        )
                        """
                    )
                    connection.execute(
                        """
                        CREATE UNIQUE INDEX one_active_loan_request_per_book
                        ON loan_requests(book_id)
                        WHERE status IN ('pending', 'approved')
                        """
                    )
                    connection.execute(
                        """
                        INSERT INTO loan_requests (book_id, user_id, status)
                        VALUES (1, ?, 'pending')
                        """,
                        (user_id,),
                    )
            finally:
                connection.close()

            loans = LoanRepository(database_path)
            existing_request = loans.list_for_user(user_id)[0]
            self.assertEqual(existing_request["status"], "pending")
            cancelled = loans.update_status(
                existing_request["id"], "cancelled", user_id=user_id
            )
            self.assertEqual(cancelled["status"], "cancelled")
            self.assertEqual(loans.pending_book_ids(), set())

    def test_registration_login_and_role_based_permissions(self):
        registration = self.register_user()
        self.assertEqual(registration.status_code, 302)
        self.assertEqual(registration.location, "/login")
        registration.close()

        login_page = self.login("leitor@example.com", "SenhaLeitor#2026")
        self.assertEqual(login_page.status_code, 200)
        self.assertIn(b"Leitor de Teste", login_page.data)
        self.assertIn(b"data-role=\"user\"", login_page.data)
        self.assertNotIn(b'id="add-book-button"', login_page.data)
        token = re.search(
            r'<meta name="csrf-token" content="([^"]+)"',
            login_page.get_data(as_text=True),
        ).group(1)
        login_page.close()

        listing = self.client.get("/api/books")
        self.assertEqual(listing.status_code, 200)
        listing.close()

        payload = {
            "title": "Livro não autorizado",
            "author": "Leitor",
            "genre": "Romance",
            "year": 2024,
            "status": "available",
        }
        denied = self.client.post(
            "/api/books",
            data=json.dumps(payload),
            content_type="application/json",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(denied.status_code, 403)
        denied.close()

        logout = self.client.post(
            "/logout",
            data={"csrf_token": token},
        )
        self.assertEqual(logout.status_code, 302)
        logout.close()
        self.assertEqual(self.client.get("/api/books").status_code, 401)

    def test_reader_requests_book_and_admin_approves_returns_or_rejects(self):
        registration = self.register_user()
        registration.close()
        self.login("leitor@example.com", "SenhaLeitor#2026")
        reader_token = re.search(
            r'<meta name="csrf-token" content="([^"]+)"',
            self.client.get("/").get_data(as_text=True),
        ).group(1)

        available_books = [
            book
            for book in self.client.get("/api/books").json["books"]
            if book["status"] == "available"
        ]
        requested_book = available_books[0]
        rejected_book = available_books[1]

        request_response = self.client.post(
            f"/api/books/{requested_book['id']}/loan-requests",
            data=json.dumps({}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_token},
        )
        self.assertEqual(request_response.status_code, 201)
        loan_request = request_response.json
        self.assertEqual(loan_request["status"], "pending")
        book_list = self.client.get("/api/books").json["books"]
        self.assertTrue(
            next(book for book in book_list if book["id"] == requested_book["id"])[
                "loan_pending"
            ]
        )
        cancelled_request = self.client.put(
            f"/api/loan-requests/{loan_request['id']}",
            data=json.dumps({"status": "cancelled"}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_token},
        )
        self.assertEqual(cancelled_request.status_code, 200)
        self.assertEqual(cancelled_request.json["status"], "cancelled")
        cancelled_book_list = self.client.get("/api/books").json["books"]
        self.assertFalse(
            next(
                book
                for book in cancelled_book_list
                if book["id"] == requested_book["id"]
            )["loan_pending"]
        )
        request_response = self.client.post(
            f"/api/books/{requested_book['id']}/loan-requests",
            data=json.dumps({}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_token},
        )
        self.assertEqual(request_response.status_code, 201)
        loan_request = request_response.json

        duplicate_request = self.client.post(
            f"/api/books/{requested_book['id']}/loan-requests",
            data=json.dumps({}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_token},
        )
        self.assertEqual(duplicate_request.status_code, 409)
        self.assertEqual(self.client.get("/api/loan-requests").status_code, 403)

        rejected_response = self.client.post(
            f"/api/books/{rejected_book['id']}/loan-requests",
            data=json.dumps({}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_token},
        )
        self.assertEqual(rejected_response.status_code, 201)
        rejected_request_id = rejected_response.json["id"]

        self.client.post("/logout", data={"csrf_token": reader_token})
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        admin_token = re.search(
            r'<meta name="csrf-token" content="([^"]+)"',
            self.client.get("/").get_data(as_text=True),
        ).group(1)

        admin_requests = self.client.get("/api/loan-requests")
        self.assertEqual(admin_requests.status_code, 200)
        self.assertEqual(len(admin_requests.json["requests"]), 3)

        approval = self.client.put(
            f"/api/loan-requests/{loan_request['id']}",
            data=json.dumps({"status": "approved"}),
            content_type="application/json",
            headers={"X-CSRF-Token": admin_token},
        )
        self.assertEqual(approval.status_code, 200)
        self.assertEqual(approval.json["status"], "approved")
        self.assertEqual(
            self.client.get(f"/api/books/{requested_book['id']}").json["status"],
            "borrowed",
        )

        blocked_delete = self.client.delete(
            f"/api/books/{requested_book['id']}",
            headers={"X-CSRF-Token": admin_token},
        )
        self.assertEqual(blocked_delete.status_code, 409)
        blocked_availability_change = self.client.put(
            f"/api/books/{requested_book['id']}",
            data=json.dumps({**requested_book, "status": "available"}),
            content_type="application/json",
            headers={"X-CSRF-Token": admin_token},
        )
        self.assertEqual(blocked_availability_change.status_code, 409)

        other_client = self.app.test_client()
        other_registration = self.register_user(
            "outro-leitor@example.com",
            "OutraSenha#2026",
            client=other_client,
        )
        self.assertEqual(other_registration.status_code, 302)
        other_registration.close()
        self.login(
            "outro-leitor@example.com", "OutraSenha#2026", client=other_client
        )
        other_token = self.csrf_token("/", client=other_client)
        other_reader_return = other_client.put(
            f"/api/loan-requests/{loan_request['id']}",
            data=json.dumps({"status": "returned"}),
            content_type="application/json",
            headers={"X-CSRF-Token": other_token},
        )
        self.assertEqual(other_reader_return.status_code, 404)
        other_reader_cancel = other_client.put(
            f"/api/loan-requests/{rejected_request_id}",
            data=json.dumps({"status": "cancelled"}),
            content_type="application/json",
            headers={"X-CSRF-Token": other_token},
        )
        self.assertEqual(other_reader_cancel.status_code, 404)

        self.client.post("/logout", data={"csrf_token": admin_token})
        self.login("leitor@example.com", "SenhaLeitor#2026")
        reader_return_token = self.csrf_token("/")
        returned = self.client.put(
            f"/api/loan-requests/{loan_request['id']}",
            data=json.dumps({"status": "returned"}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_return_token},
        )
        self.assertEqual(returned.status_code, 200)
        self.assertEqual(returned.json["status"], "returned")
        self.assertEqual(
            self.client.get(f"/api/books/{requested_book['id']}").json["status"],
            "available",
        )
        available_listing = self.client.get("/api/books").json["books"]
        self.assertFalse(
            next(book for book in available_listing if book["id"] == requested_book["id"])[
                "loan_pending"
            ]
        )

        self.client.post("/logout", data={"csrf_token": reader_return_token})
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        admin_token = self.csrf_token("/", self.client)
        rejection = self.client.put(
            f"/api/loan-requests/{rejected_request_id}",
            data=json.dumps({"status": "rejected"}),
            content_type="application/json",
            headers={"X-CSRF-Token": admin_token},
        )
        self.assertEqual(rejection.status_code, 200)
        self.assertEqual(rejection.json["status"], "rejected")

    def test_reader_can_clear_closed_history_without_deleting_active_loan(self):
        registration = self.register_user()
        registration.close()
        self.login("leitor@example.com", "SenhaLeitor#2026")
        reader_token = re.search(
            r'<meta name="csrf-token" content="([^"]+)"',
            self.client.get("/").get_data(as_text=True),
        ).group(1)
        available_books = [
            book
            for book in self.client.get("/api/books").json["books"]
            if book["status"] == "available"
        ]
        closed_book, active_book = available_books[:2]

        closed_request = self.client.post(
            f"/api/books/{closed_book['id']}/loan-requests",
            data=json.dumps({}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_token},
        ).json
        cancelled = self.client.put(
            f"/api/loan-requests/{closed_request['id']}",
            data=json.dumps({"status": "cancelled"}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_token},
        )
        self.assertEqual(cancelled.status_code, 200)

        active_request = self.client.post(
            f"/api/books/{active_book['id']}/loan-requests",
            data=json.dumps({}),
            content_type="application/json",
            headers={"X-CSRF-Token": reader_token},
        ).json
        self.client.post("/logout", data={"csrf_token": reader_token})
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        admin_token = self.csrf_token("/")
        approved = self.client.put(
            f"/api/loan-requests/{active_request['id']}",
            data=json.dumps({"status": "approved"}),
            content_type="application/json",
            headers={"X-CSRF-Token": admin_token},
        )
        self.assertEqual(approved.status_code, 200)

        self.client.post("/logout", data={"csrf_token": admin_token})
        self.login("leitor@example.com", "SenhaLeitor#2026")
        reader_token = self.csrf_token("/")
        clear_response = self.client.delete(
            "/api/my-loan-requests/history",
            headers={"X-CSRF-Token": reader_token},
        )
        self.assertEqual(clear_response.status_code, 200)
        self.assertEqual(clear_response.json["deleted"], 1)

        remaining_requests = self.client.get("/api/my-loan-requests").json["requests"]
        self.assertEqual(len(remaining_requests), 1)
        self.assertEqual(remaining_requests[0]["status"], "approved")
        self.assertEqual(
            self.client.get(f"/api/books/{active_book['id']}").json["status"],
            "borrowed",
        )

    def test_api_supports_crud_and_preserves_json_errors(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = re.search(
            r'<meta name="csrf-token" content="([^"]+)"',
            self.client.get("/").get_data(as_text=True),
        ).group(1)
        payload = {
            "title": "Livro Flask",
            "author": "Autora Exemplo",
            "genre": "Romance",
            "year": 2024,
            "isbn": "",
            "description": "",
            "status": "available",
        }
        missing_csrf = self.client.post(
            "/api/books",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(missing_csrf.status_code, 400)
        missing_csrf.close()

        created_response = self.client.post(
            "/api/books",
            data=json.dumps(payload),
            content_type="application/json",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(created_response.status_code, 201)
        book_id = created_response.json["id"]

        self.assertEqual(self.client.get(f"/api/books/{book_id}").status_code, 200)
        updated_response = self.client.put(
            f"/api/books/{book_id}",
            data=json.dumps({**payload, "title": "Livro atualizado"}),
            content_type="application/json",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(updated_response.status_code, 200)
        self.assertEqual(updated_response.json["title"], "Livro atualizado")
        self.assertEqual(
            self.client.delete(
                f"/api/books/{book_id}", headers={"X-CSRF-Token": token}
            ).status_code,
            200,
        )

        invalid_json = self.client.post(
            "/api/books",
            data="{",
            content_type="application/json",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(invalid_json.status_code, 400)
        self.assertIn("JSON", invalid_json.json["error"])

    def test_api_rejects_oversized_request_with_json(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = re.search(
            r'<meta name="csrf-token" content="([^"]+)"',
            self.client.get("/").get_data(as_text=True),
        ).group(1)
        response = self.client.post(
            "/api/books",
            data=b"x" * 16_385,
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 413)
        self.assertIn("limite", response.json["error"])


if __name__ == "__main__":
    unittest.main()
