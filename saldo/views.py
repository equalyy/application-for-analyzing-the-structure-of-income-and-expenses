import csv
import hashlib
import io
import json
import secrets
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from flask import (
    Blueprint, abort, flash, redirect, render_template, request, send_from_directory,
    session, url_for,
)

from . import db, domain

pages = Blueprint("pages", __name__)
COLORS = ("#6a5fc1", "#fa7faa", "#422082", "#aa98ee", "#79628c", "#e7d6f1")


def period_values(default_start, default_end, prefix=""):
    start_key, end_key = prefix + "start", prefix + "end"
    start = request.args.get(start_key, default_start.isoformat())
    end = request.args.get(end_key, default_end.isoformat())
    errors = {}
    for key, value in ((start_key, start), (end_key, end)):
        try:
            domain.iso_date(value)
        except ValueError as exc:
            errors[key] = str(exc)
    if not errors and start > end:
        errors[end_key] = "Конец периода не может быть раньше начала."
    return start, end, errors


@pages.get("/")
def structure():
    bounds = db.operation_date_bounds()
    first = domain.iso_date(bounds[0]) if bounds[0] else domain.today()
    last = domain.iso_date(bounds[1]) if bounds[1] else first
    start, end, errors = period_values(domain.month_start(first), domain.month_end(last))
    kind = request.args.get("type", "expense")
    if kind not in domain.TYPE_NAMES:
        kind = "expense"
    rows = db.list_operations(start, end) if not errors else []
    categories = {key: domain.shares(rows, key) for key in domain.TYPE_NAMES}
    chart_data = {
        key: {
            "labels": [group["name"] for group in groups],
            "cents": [group["cents"] for group in groups],
            "colors": [COLORS[index % len(COLORS)] for index in range(len(groups))],
        }
        for key, groups in categories.items()
    }
    return render_template(
        "structure.html", start=start, end=end, errors=errors, kind=kind,
        rows=rows, totals=domain.totals(rows), categories=categories,
        top_expenses=categories["expense"][:5], chart_data=chart_data,
        demo_count=sum(row["is_demo"] for row in rows),
    ), 400 if errors else 200


def comparison_periods():
    first_day, last_day = db.operation_date_bounds()
    last = domain.iso_date(last_day) if last_day else domain.today()
    first = domain.iso_date(first_day) if first_day else last
    month_count = (last.year - first.year) * 12 + last.month - first.month + 1
    current_month = domain.month_start(last)
    if month_count >= 4:
        current_month = domain.previous_month(current_month)
    base_last = domain.previous_month(current_month)
    base_first = domain.previous_month(base_last) if month_count >= 4 else base_last
    start, end, errors = period_values(current_month, domain.month_end(last))
    base_start, base_end, base_errors = period_values(
        base_first, domain.month_end(base_last), "base_"
    )
    return start, end, base_start, base_end, errors | base_errors


@pages.get("/dynamics")
def dynamics():
    start, end, base_start, base_end, errors = comparison_periods()
    current = db.list_operations(start, end) if not errors else []
    base = db.list_operations(base_start, base_end) if not errors else []
    chart_start, chart_end = min(start, base_start), max(end, base_end)
    chart_rows = db.list_operations(chart_start, chart_end) if not errors else []
    return render_template(
        "dynamics.html", start=start, end=end, base_start=base_start, base_end=base_end,
        errors=errors, comparison=domain.compare(current, base) if not errors else [],
        chart_start=chart_start, chart_end=chart_end,
        monthly=domain.monthly(chart_rows, chart_start, chart_end) if chart_rows else [],
        demo_count=sum(row["is_demo"] for row in chart_rows),
    ), 400 if errors else 200


@pages.get("/dynamics/export.csv")
def export_csv():
    start, end, base_start, base_end, errors = comparison_periods()
    if errors:
        abort(400, description="Исправьте границы периодов перед экспортом.")
    comparison = domain.compare(db.list_operations(start, end), db.list_operations(base_start, base_end))
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=";")
    writer.writerow((
        "Тип", "Категория", f"Текущий период {start} — {end}, ₽",
        f"Базовый период {base_start} — {base_end}, ₽", "Изменение, ₽", "Изменение, %",
    ))
    for row in comparison:
        writer.writerow((
            row["group"], domain.safe_csv_text(row["name"]),
            domain.money(row["current"], currency=False).replace("\u202f", "").replace("−", "-"),
            domain.money(row["base"], currency=False).replace("\u202f", "").replace("−", "-"),
            domain.money(row["delta"], currency=False).replace("\u202f", "").replace("−", "-"),
            domain.percent(row["relative"]).replace("\u00a0%", "").replace("−", "-"),
        ))
    return ("\ufeff" + stream.getvalue(), 200, {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": 'attachment; filename="saldo-comparison.csv"',
    })


@pages.get("/operations")
def operations():
    conn = db.connection()
    batches = conn.execute(
        "SELECT * FROM import_batches ORDER BY imported_at DESC, id DESC"
    ).fetchall()
    duplicates = db.duplicate_demo_batches(conn)
    return render_template(
        "operations.html", operations=db.list_operations(),
        batches=[dict(row, duplicate_demo=row["id"] in duplicates,
                      display_time=datetime.fromisoformat(row["imported_at"])
                      .astimezone(domain.MOSCOW).strftime("%d.%m.%Y %H:%M")) for row in batches],
    )


@pages.route("/operations/new", methods=["GET", "POST"])
def new_operation():
    fields = {"date": domain.today().isoformat(), "type": request.args.get("type", "expense")}
    errors = {}
    if request.method == "POST":
        fields = request.form
        record, errors = domain.validate_operation(fields)
        if not errors:
            conn = db.connection()
            with conn:
                db.insert_operation(conn, record)
            flash("Операция сохранена.")
            return redirect(url_for("pages.operations", _anchor="journal"), code=303)
    categories = db.connection().execute(
        "SELECT name, type FROM categories ORDER BY name_key"
    ).fetchall()
    return render_template(
        "operation_form.html", fields=fields, errors=errors, categories=categories
    ), 422 if errors else 200


@pages.route("/operations/<int:operation_id>/delete", methods=["GET", "POST"])
def delete_operation(operation_id):
    conn = db.connection()
    operation = conn.execute(
        "SELECT o.*, c.name AS category FROM operations o "
        "JOIN categories c ON c.id = o.category_id WHERE o.id = ?",
        (operation_id,),
    ).fetchone()
    if not operation:
        abort(404)
    if request.method == "POST":
        with conn:
            removed = conn.execute("DELETE FROM operations WHERE id = ?", (operation_id,)).rowcount
        if not removed:
            abort(404)
        flash("Операция удалена.")
        return redirect(url_for("pages.operations", _anchor="journal"), code=303)
    return render_template("delete.html", operation=operation)


@pages.get("/examples/<name>")
def example(name):
    if name not in {"template.csv", "valid.csv", "invalid.csv", "demo.csv"}:
        abort(404)
    return send_from_directory(db.EXAMPLES, name, as_attachment=True)


@pages.post("/operations/import/preview")
def import_preview():
    file = request.files.get("file")
    if not file or not file.filename:
        return render_template("import.html", errors=["Выберите CSV-файл."]), 422
    filename = file.filename.replace("\\", "/").rsplit("/", 1)[-1][:255]
    content = file.read()
    fingerprint = hashlib.sha256(content).hexdigest()
    conn = db.connection()
    if fingerprint in db.demo_hashes() and db.demo_loaded(conn):
        return render_template("import.html", errors=["Учебный набор уже загружен."]), 409
    if conn.execute("SELECT 1 FROM import_batches WHERE file_hash = ?", (fingerprint,)).fetchone():
        return render_template("import.html", errors=["Этот файл уже был импортирован."]), 409
    records, errors = domain.parse_csv(content)
    if errors:
        return render_template("import.html", errors=errors, filename=filename), 422
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    with conn:
        conn.execute("DELETE FROM import_previews WHERE prepared_at < ?",
                     ((now - timedelta(hours=24)).isoformat(),))
        conn.execute(
            "INSERT INTO import_previews VALUES (?, ?, ?, ?, ?, ?)",
            (token, session["csrf_token"], filename, fingerprint,
             json.dumps([asdict(record) for record in records], ensure_ascii=False), now.isoformat()),
        )
    return render_template("import.html", filename=filename, records=records, token=token)


@pages.post("/operations/import/confirm")
def import_confirm():
    token = request.form.get("token", "")
    conn = db.connection()
    now = datetime.now(timezone.utc)
    minimum_time = (now - timedelta(hours=24)).isoformat()
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        preview = conn.execute(
            "SELECT * FROM import_previews WHERE token = ? AND owner = ? AND prepared_at >= ?",
            (token, session["csrf_token"], minimum_time),
        ).fetchone()
        if not preview:
            return render_template(
                "import.html", errors=["Проверка устарела или уже подтверждена. Загрузите файл снова."]
            ), 409
        conn.execute("DELETE FROM import_previews WHERE token = ?", (token,))
        is_demo = preview["file_hash"] in db.demo_hashes()
        if is_demo and db.demo_loaded(conn):
            return render_template("import.html", errors=["Учебный набор уже загружен."]), 409
        records = [domain.Operation(**item) for item in json.loads(preview["rows_json"])]
        batch = conn.execute(
            "INSERT INTO import_batches (filename, imported_at, row_count, file_hash) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (file_hash) DO NOTHING",
            (preview["filename"], now.isoformat(), len(records), preview["file_hash"]),
        )
        if not batch.rowcount:
            return render_template("import.html", errors=["Этот файл уже был импортирован."]), 409
        for record in records:
            db.insert_operation(conn, record, batch_id=batch.lastrowid, demo=is_demo)
    flash(f"Импорт завершён. Принято строк: {len(records)}.")
    return redirect(url_for("pages.operations", _anchor="journal"), code=303)
