from pathlib import Path

from flask import current_app, g
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    event_date TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photo_albums (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    event_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    album_id INTEGER NOT NULL REFERENCES photo_albums(id) ON DELETE CASCADE,
    filename TEXT NOT NULL UNIQUE,
    original_filename TEXT NOT NULL,
    caption TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_admins_username_lower
    ON admins (LOWER(username));
"""

POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id BIGSERIAL PRIMARY KEY,
    username TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
);
CREATE TABLE IF NOT EXISTS activities (
    id BIGSERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    event_date TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tips (
    id BIGSERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photo_albums (
    id BIGSERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    event_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photos (
    id BIGSERIAL PRIMARY KEY,
    album_id BIGINT NOT NULL REFERENCES photo_albums(id) ON DELETE CASCADE,
    filename TEXT NOT NULL UNIQUE,
    original_filename TEXT NOT NULL,
    caption TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_admins_username_lower
    ON admins (LOWER(username));
"""


class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class Result:
    def __init__(self, result):
        self._result = result

    def fetchone(self):
        row = self._result.mappings().fetchone()
        return Row(row) if row is not None else None

    def fetchall(self):
        return [Row(row) for row in self._result.mappings().fetchall()]

    @property
    def rowcount(self):
        return self._result.rowcount


class DatabaseConnection:
    def __init__(self, connection: Connection):
        self._connection = connection
        self._transaction = None

    @staticmethod
    def _statement_and_parameters(statement, parameters):
        if isinstance(parameters, dict):
            return statement, parameters
        values = tuple(parameters or ())
        pieces = statement.split("?")
        if len(pieces) - 1 != len(values):
            if values:
                raise ValueError("SQL parameter count does not match placeholders.")
            return statement, {}
        named_statement = pieces[0]
        bindings = {}
        for index, value in enumerate(values):
            key = f"param_{index}"
            named_statement += f":{key}{pieces[index + 1]}"
            bindings[key] = value
        return named_statement, bindings

    def execute(self, statement, parameters=()):
        named_statement, bindings = self._statement_and_parameters(
            statement,
            parameters,
        )
        return Result(self._connection.execute(text(named_statement), bindings))

    def executemany(self, statement, parameter_rows):
        parameter_rows = list(parameter_rows)
        if not parameter_rows:
            return Result(self._connection.execute(text(statement), {}))
        named_statement, _ = self._statement_and_parameters(
            statement,
            parameter_rows[0],
        )
        bindings = [
            self._statement_and_parameters(statement, row)[1]
            for row in parameter_rows
        ]
        return Result(self._connection.execute(text(named_statement), bindings))

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()

    def __enter__(self):
        if self._connection.in_transaction():
            self._connection.commit()
        self._transaction = self._connection.begin()
        self._transaction.__enter__()
        return self

    def __exit__(self, error_type, error, traceback):
        transaction = self._transaction
        self._transaction = None
        return transaction.__exit__(error_type, error, traceback)


def _normalized_database_url():
    url = current_app.config["DATABASE_URL"]
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_engine() -> Engine:
    url = _normalized_database_url()
    cached = current_app.extensions.get("club_database_engine")
    if cached and cached[0] == url:
        return cached[1]
    if cached:
        cached[1].dispose()

    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        if engine.url.database not in (None, "", ":memory:"):
            Path(engine.url.database).parent.mkdir(parents=True, exist_ok=True)

        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.close()

    schema = POSTGRES_SCHEMA if engine.dialect.name == "postgresql" else SQLITE_SCHEMA
    with engine.begin() as connection:
        for statement in schema.split(";"):
            if statement.strip():
                connection.execute(text(statement))
    current_app.extensions["club_database_engine"] = (url, engine)
    return engine


def get_db() -> DatabaseConnection:
    if "db" not in g:
        g.db = DatabaseConnection(get_engine().connect())
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        if connection._connection.in_transaction():
            connection.rollback()
        connection.close()


def content_is_imported(connection=None):
    connection = connection or get_db()
    row = connection.execute(
        "SELECT value FROM settings WHERE key = ?",
        ("content_imported",),
    ).fetchone()
    return row is not None and row["value"] == "1"


def mark_content_imported(connection):
    connection.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        ("content_imported", "1"),
    )
