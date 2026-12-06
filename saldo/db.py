import sqlite3
from pathlib import Path

from flask import current_app, g

from .domain import parse_csv

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def connection():
    if "db" not in g:
        db = sqlite3.connect(current_app.config["DATABASE"])
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        g.db = db
    return g.db


def close(_error=None):
    if (db := g.pop("db", None)) is not None:
        db.close()


def initialize():
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    connection().executescript(schema)


def insert_operation(db, operation, *, batch_id=None, demo=False):
    key = operation.category.casefold()
    db.execute(
        "INSERT INTO categories (name, name_key, type) VALUES (?, ?, ?) "
        "ON CONFLICT (type, name_key) DO NOTHING",
        (operation.category, key, operation.type),
    )
    category_id = db.execute(
        "SELECT id FROM categories WHERE type = ? AND name_key = ?",
        (operation.type, key),
    ).fetchone()["id"]
    db.execute(
        "INSERT INTO operations (date, type, category_id, amount_cents, comment, batch_id, is_demo) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (operation.date, operation.type, category_id, operation.amount_cents,
         operation.comment, batch_id, demo),
    )


def seed_examples(*, first_run=False):
    db = connection()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM settings WHERE key = 'demo_seeded'").fetchone():
            return 0
        if first_run and db.execute("SELECT 1 FROM operations LIMIT 1").fetchone():
            return 0
        operations, errors = parse_csv((EXAMPLES / "demo.csv").read_bytes())
        if errors:
            raise RuntimeError(f"Некорректный учебный набор: {errors}")
        for operation in operations:
            insert_operation(db, operation, demo=True)
        db.execute("INSERT INTO settings (key, value) VALUES ('demo_seeded', '1')")
        return len(operations)


def list_operations(start=None, end=None):
    query = """
        SELECT o.*, c.name AS category, b.filename AS filename
        FROM operations AS o
        JOIN categories AS c ON c.id = o.category_id
        LEFT JOIN import_batches AS b ON b.id = o.batch_id
    """
    if start is not None:
        return connection().execute(
            query + " WHERE o.date BETWEEN ? AND ? ORDER BY o.date DESC, o.id DESC",
            (start, end),
        ).fetchall()
    return connection().execute(query + " ORDER BY o.date DESC, o.id DESC").fetchall()
