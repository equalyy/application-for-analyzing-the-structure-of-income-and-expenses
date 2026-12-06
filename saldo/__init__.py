import hashlib
import hmac
import os
import secrets
from pathlib import Path

from flask import Flask, abort, render_template, request, session

from . import db, domain


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=Path(app.instance_path) / "saldo.sqlite3",
        SECRET_KEY=os.getenv("SALDO_SECRET_KEY") or secrets.token_hex(32),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
        AUTO_SEED=True,
    )
    if config:
        app.config.update(config)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(db.close)

    @app.before_request
    def protect_writes():
        if request.method == "POST":
            expected = session.get("csrf_token")
            received = request.form.get("csrf_token", "")
            if not expected or not hmac.compare_digest(expected.encode(), received.encode()):
                abort(400, description="Форма устарела. Обновите страницу и повторите действие.")

    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    chart_source = Path(app.static_folder, "charts.js").read_bytes()
    app.jinja_env.globals.update(
        csrf_token=csrf_token, type_names=domain.TYPE_NAMES,
        charts_version=hashlib.sha256(chart_source).hexdigest()[:12],
    )
    app.jinja_env.filters.update(
        money=domain.money,
        percent=domain.percent,
        ru_date=lambda value: domain.iso_date(value).strftime("%d.%m.%Y"),
    )

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def show_error(error):
        messages = {
            400: error.description,
            404: "Страница или операция не найдена.",
            413: "Файл слишком большой. Максимальный размер запроса — 2 МБ.",
        }
        return render_template("error.html", message=messages[error.code]), error.code

    @app.after_request
    def secure_response(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        return response

    from .views import pages

    app.register_blueprint(pages)

    @app.cli.command("seed-demo")
    def seed_demo():
        count = db.seed_examples()
        print(f"Добавлено учебных операций: {count}." if count else "Учебный набор уже загружен.")

    with app.app_context():
        db.initialize()
        if app.config["AUTO_SEED"]:
            db.seed_examples(first_run=True)
    return app
