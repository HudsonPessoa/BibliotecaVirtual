import json
import logging
import os
import re
import secrets
import sqlite3
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash

from controllers.book_controller import BookController
from models.book_repository import BookRepository
from models.loan_repository import (
    ActiveLoanRequestError,
    BookNotFoundError,
    BookUnavailableError,
    InvalidLoanRequestTransitionError,
    LoanRepository,
    LoanRequestNotFoundError,
)
from models.user_repository import UserRepository


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
TEMPLATE_DIR = ROOT / "templates"
MAX_REQUEST_SIZE = 16_384
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128


def create_app(
    database_path=None,
    admin_email=None,
    admin_password=None,
    secret_key=None,
):
    app = Flask(
        __name__,
        static_folder=str(STATIC_DIR),
        static_url_path="",
        template_folder=str(TEMPLATE_DIR),
    )
    app.config.update(
        MAX_CONTENT_LENGTH=MAX_REQUEST_SIZE,
        SECRET_KEY=secret_key or os.environ.get("BIBLIOTECA_SECRET_KEY") or secrets.token_hex(32),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("BIBLIOTECA_COOKIE_SECURE", "").lower()
        == "true",
    )

    path = database_path or os.environ.get(
        "BIBLIOTECA_DB_PATH", str(ROOT / "data" / "biblioteca.db")
    )
    repository = BookRepository(Path(path))
    users = UserRepository(Path(path))
    loans = LoanRepository(Path(path))
    controller = BookController(repository)

    admin_email = (
        admin_email
        if admin_email is not None
        else os.environ.get("BIBLIOTECA_ADMIN_EMAIL")
    )
    admin_password = (
        admin_password
        if admin_password is not None
        else os.environ.get("BIBLIOTECA_ADMIN_PASSWORD")
    )
    if admin_email is None or admin_password is None:
        raise ValueError(
            "Configure BIBLIOTECA_ADMIN_EMAIL e BIBLIOTECA_ADMIN_PASSWORD juntos."
        )
    normalized_email = admin_email.strip().casefold()
    if not _is_valid_email(normalized_email):
        raise ValueError("BIBLIOTECA_ADMIN_EMAIL deve conter um e-mail válido.")
    if not MIN_PASSWORD_LENGTH <= len(admin_password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"A senha do administrador deve ter entre {MIN_PASSWORD_LENGTH} "
            f"e {MAX_PASSWORD_LENGTH} caracteres."
        )
    users.provision_admin(
        "Administrador",
        normalized_email,
        generate_password_hash(admin_password),
    )

    def csrf_token():
        token = session.get("_csrf_token")
        if token is None:
            token = secrets.token_urlsafe(32)
            session["_csrf_token"] = token
        return token

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def load_user_and_enforce_access():
        user_id = session.get("user_id")
        g.current_user = users.get_by_id(user_id) if isinstance(user_id, int) else None
        if "user_id" in session and g.current_user is None:
            session.clear()

        if request.method in {"POST", "PUT", "DELETE"}:
            expected_token = session.get("_csrf_token")
            supplied_token = request.headers.get("X-CSRF-Token") or request.form.get(
                "csrf_token"
            )
            if (
                not expected_token
                or not supplied_token
                or not secrets.compare_digest(expected_token, supplied_token)
            ):
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Token de segurança inválido."}), 400
                abort(400)

        if request.path.startswith("/api/"):
            if g.current_user is None:
                return jsonify({"error": "Faça login para acessar a biblioteca."}), 401
            is_loan_request = (
                request.method == "POST"
                and re.fullmatch(
                    r"/api/books/[1-9]\d*/loan-requests", request.path
                )
                is not None
            )
            is_loan_status_update = (
                request.method == "PUT"
                and re.fullmatch(r"/api/loan-requests/[1-9]\d*", request.path)
                is not None
            )
            is_history_clear = (
                request.method == "DELETE"
                and request.path == "/api/my-loan-requests/history"
            )
            if (
                request.method in {"POST", "PUT", "DELETE"}
                and g.current_user["role"] != "admin"
                and not is_loan_request
                and not is_loan_status_update
                and not is_history_clear
            ):
                return jsonify(
                    {"error": "Somente o administrador pode alterar o acervo."}
                ), 403

        if request.endpoint == "index" and g.current_user is None:
            return redirect(url_for("login"))

    @app.get("/")
    def index():
        return render_template("pagina-inicial.html", current_user=g.current_user)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.current_user is not None:
            return redirect(url_for("index"))
        if request.method == "GET":
            return render_template("login.html")

        email = request.form.get("email", "").strip().casefold()
        password = request.form.get("password", "")
        user = users.get_by_email(email)
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("E-mail ou senha inválidos.", "error")
            return render_template("login.html"), 401

        session.clear()
        session["user_id"] = user["id"]
        csrf_token()
        return redirect(url_for("index"))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.current_user is not None:
            return redirect(url_for("index"))
        if request.method == "GET":
            return render_template("register.html")

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().casefold()
        password = request.form.get("password", "")
        password_confirmation = request.form.get("password_confirmation", "")

        if not name or len(name) > 80:
            flash("Informe um nome com no máximo 80 caracteres.", "error")
            return render_template("register.html"), 400
        if not _is_valid_email(email):
            flash("Informe um endereço de e-mail válido.", "error")
            return render_template("register.html"), 400
        if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
            flash(
                f"A senha deve ter entre {MIN_PASSWORD_LENGTH} e {MAX_PASSWORD_LENGTH} caracteres.",
                "error",
            )
            return render_template("register.html"), 400
        if password != password_confirmation:
            flash("As senhas não correspondem.", "error")
            return render_template("register.html"), 400

        try:
            users.create_user(name, email, generate_password_hash(password))
        except sqlite3.IntegrityError:
            flash("Já existe uma conta com este e-mail.", "error")
            return render_template("register.html"), 409

        flash("Conta criada. Entre com seu e-mail e senha.", "success")
        return redirect(url_for("login"))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route(
        "/api/",
        defaults={"api_path": ""},
        methods=["GET", "POST", "PUT", "DELETE"],
    )
    @app.route(
        "/api/<path:api_path>",
        methods=["GET", "POST", "PUT", "DELETE"],
    )
    def handle_api(api_path):
        api_path = f"/api/{api_path}"
        payload = None
        if request.method in ("POST", "PUT"):
            try:
                payload = json.loads(request.get_data(cache=False))
            except (ValueError, UnicodeDecodeError):
                return jsonify({"error": "Envie um corpo JSON válido."}), 400

        if request.method == "GET" and api_path == "/api/my-loan-requests":
            return jsonify({"requests": loans.list_for_user(g.current_user["id"])})

        if request.method == "DELETE" and api_path == "/api/my-loan-requests/history":
            deleted_count = loans.delete_history_for_user(g.current_user["id"])
            return jsonify(
                {
                    "deleted": deleted_count,
                    "message": "Histórico de empréstimos apagado.",
                }
            )

        if request.method == "GET" and api_path == "/api/loan-requests":
            if g.current_user["role"] != "admin":
                return jsonify(
                    {"error": "Somente o administrador pode consultar as solicitações."}
                ), 403
            return jsonify({"requests": loans.list_all()})

        request_match = re.fullmatch(
            r"/api/books/([1-9]\d*)/loan-requests", api_path
        )
        if request.method == "POST" and request_match:
            try:
                loan_request = loans.request_book(
                    int(request_match.group(1)), g.current_user["id"]
                )
            except BookNotFoundError:
                return jsonify({"error": "Livro não encontrado."}), 404
            except BookUnavailableError:
                return jsonify({"error": "Este livro não está disponível."}), 409
            except ActiveLoanRequestError:
                return jsonify(
                    {"error": "Este livro já possui uma solicitação ou empréstimo ativo."}
                ), 409
            return jsonify(loan_request), 201

        update_match = re.fullmatch(r"/api/loan-requests/([1-9]\d*)", api_path)
        if request.method == "PUT" and update_match:
            target_status = payload.get("status") if isinstance(payload, dict) else None
            if not isinstance(target_status, str) or target_status not in {
                "approved", "rejected", "returned", "cancelled"
            }:
                return jsonify(
                    {"error": "Informe approved, rejected ou returned."}
                ), 400
            user_id = None
            if g.current_user["role"] != "admin":
                if target_status not in {"returned", "cancelled"}:
                    return jsonify(
                        {"error": "Leitores só podem devolver empréstimos ou cancelar seus próprios pedidos."}
                    ), 403
                user_id = g.current_user["id"]
            try:
                loan_request = loans.update_status(
                    int(update_match.group(1)), target_status, user_id=user_id
                )
            except LoanRequestNotFoundError:
                return jsonify({"error": "Solicitação não encontrada."}), 404
            except BookUnavailableError:
                return jsonify(
                    {"error": "O livro não está disponível para aprovação."}
                ), 409
            except InvalidLoanRequestTransitionError:
                return jsonify(
                    {"error": "Esta mudança não é permitida para o status atual."}
                ), 409
            return jsonify(loan_request)

        book_match = re.fullmatch(r"/api/books/([1-9]\d*)", api_path)
        if book_match and request.method in {"PUT", "DELETE"}:
            active_status = loans.active_status_for_book(int(book_match.group(1)))
            if request.method == "DELETE" and active_status is not None:
                return jsonify(
                    {"error": "Não é possível remover um livro com solicitação ou empréstimo ativo."}
                ), 409
            if isinstance(payload, dict) and "status" in payload:
                if active_status == "approved" and payload["status"] != "borrowed":
                    return jsonify(
                        {"error": "Registre a devolução antes de alterar a disponibilidade."}
                    ), 409
                if active_status == "pending" and payload["status"] != "available":
                    return jsonify(
                        {"error": "Resolva a solicitação pendente antes de alterar a disponibilidade."}
                    ), 409

        status, response = controller.handle(
            request.method,
            api_path,
            request.query_string.decode("utf-8", errors="replace"),
            payload,
        )
        if request.method == "GET" and api_path == "/api/books" and status == 200:
            pending_book_ids = loans.pending_book_ids()
            for book in response["books"]:
                book["loan_pending"] = book["id"] in pending_book_ids
        return jsonify(response), status

    @app.errorhandler(RequestEntityTooLarge)
    def handle_request_too_large(_error):
        return jsonify({"error": "A solicitação excede o limite permitido."}), 413

    @app.after_request
    def add_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        return response

    return app


def _is_valid_email(email):
    return len(email) <= 254 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is not None


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    host = os.environ.get("BIBLIOTECA_HOST", "127.0.0.1")
    port = int(os.environ.get("BIBLIOTECA_PORT", "8000"))
    logging.info("Biblioteca Virtual disponível em http://%s:%s", host, port)
    application = create_app()
    application.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
