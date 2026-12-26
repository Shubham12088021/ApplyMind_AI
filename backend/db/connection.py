"""Resolve database configuration consistently for migrations and sessions."""

import os
import sqlite3
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL, make_url

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_URL = "sqlite:///data/applymind.db"


def database_url() -> URL:
    value = os.environ.get("DATABASE_URL", dotenv_values(ROOT / ".env").get("DATABASE_URL", DEFAULT_URL))
    if not value:
        raise ValueError("DATABASE_URL must contain a database connection URL")
    url = make_url(value)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:"):
        url = url.set(database=str((ROOT / url.database).resolve()))
    return url


def build_engine(url: URL | None = None) -> Engine:
    url = url or database_url()
    if url.get_backend_name() == "sqlite":
        if url.database and url.database != ":memory:":
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"autocommit": sqlite3.LEGACY_TRANSACTION_CONTROL, "timeout": 30})

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record):
            # SQLAlchemy owns BEGIN, so write transactions reserve SQLite's writer
            # before any snapshot is taken by connection initialization or a read.
            connection.isolation_level = None
            connection.execute("PRAGMA foreign_keys = ON").close()
            if url.database and url.database != ":memory:":
                cursor = connection.execute("PRAGMA journal_mode")
                mode = cursor.fetchone()[0]
                cursor.close()
                if mode.lower() != "wal":
                    connection.execute("PRAGMA journal_mode=WAL").close()

        @event.listens_for(engine, "begin")
        def begin_transaction(connection):
            connection.exec_driver_sql("BEGIN IMMEDIATE" if connection.get_execution_options().get("sqlite_write") else "BEGIN")

        return engine
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)
