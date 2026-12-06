import hashlib
import sqlite3
from codecs import BOM_UTF8
from pathlib import Path

from flask import current_app, g

from .domain import parse_csv

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
DEMO_FILE = EXAMPLES / "demo.csv"
DEMO_DUPLICATES = """
    WITH demo_batches AS (
        SELECT id FROM import_batches WHERE file_hash IN (?, ?, ?, ?)
    ),
    duplicate_batches AS (
        SELECT id FROM demo_batches
        WHERE EXISTS (SELECT 1 FROM settings WHERE key = 'demo_seeded')
        OR id > (SELECT min(id) FROM demo_batches)
    )
"""
REPORT_ROWS = """
    FROM operations AS o
    JOIN categories AS c ON c.id = o.category_id
    LEFT JOIN import_batches AS b ON o.batch_id = b.id
    WHERE NOT EXISTS (SELECT 1 FROM duplicate_batches WHERE id = o.batch_id)
"""


def demo_hashes():
    # The same distributed file can have Unix or Windows line endings and a UTF-8 BOM.
    unix = DEMO_FILE.read_bytes().removeprefix(BOM_UTF8).replace(b"\r\n", b"\n")
    windows = unix.replace(b"\n", b"\r\n")
    return tuple(hashlib.sha256(prefix + data).hexdigest()
                 for prefix in (b"", BOM_UTF8) for data in (unix, windows))


def demo_loaded(db):
    return db.execute("""
        SELECT 1 FROM settings WHERE key = 'demo_seeded'
        UNION ALL
        SELECT 1 FROM import_batches WHERE file_hash IN (?, ?, ?, ?)
        LIMIT 1
    """, demo_hashes()).fetchone() is not None


def duplicate_demo_batches(db):
    rows = db.execute(DEMO_DUPLICATES + "SELECT id FROM duplicate_batches", demo_hashes())
    return {row["id"] for row in rows}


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
        if demo_loaded(db):
            return 0
        if first_run and db.execute("SELECT 1 FROM operations LIMIT 1").fetchone():
            return 0
        operations, errors = parse_csv(DEMO_FILE.read_bytes())
        if errors:
            raise RuntimeError(f"Некорректный учебный набор: {errors}")
        for operation in operations:
            insert_operation(db, operation, demo=True)
        db.execute("INSERT INTO settings (key, value) VALUES ('demo_seeded', '1')")
        return len(operations)


def list_operations(start=None, end=None):
    query = DEMO_DUPLICATES + "SELECT o.*, c.name AS category, b.filename AS filename " + REPORT_ROWS
    params = demo_hashes()
    if start is not None:
        query += " AND o.date BETWEEN ? AND ?"
        params += (start, end)
    return connection().execute(query + " ORDER BY o.date DESC, o.id DESC", params).fetchall()


def operation_date_bounds():
    query = DEMO_DUPLICATES + "SELECT min(o.date), max(o.date) " + REPORT_ROWS
    return connection().execute(query, demo_hashes()).fetchone()
