CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('income', 'expense')),
    UNIQUE (type, name_key)
);

CREATE TABLE IF NOT EXISTS import_batches (
    id INTEGER PRIMARY KEY,
    filename TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count > 0),
    file_hash TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('income', 'expense')),
    category_id INTEGER NOT NULL REFERENCES categories (id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    comment TEXT NOT NULL,
    batch_id INTEGER REFERENCES import_batches (id),
    is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1))
);

CREATE INDEX IF NOT EXISTS operations_date ON operations (date, id);

CREATE TABLE IF NOT EXISTS import_previews (
    token TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    rows_json TEXT NOT NULL,
    prepared_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
