"""SQLite locally; transactional Postgres on hosted deployments."""
from contextlib import contextmanager
import os
import sqlite3


def url():
    return os.getenv("TUTOR_DATABASE_URL") or os.getenv("DATABASE_URL")


class PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, parameters=()):
        # Application SQL uses positional SQLite placeholders, never interpolated values.
        return self.connection.execute(query.replace("?", "%s"), parameters)


@contextmanager
def connect(local_path):
    if url():
        import psycopg
        # Use the provider's pooled connection URL; disable server-side prepared statements
        # for transaction-pool compatibility. Never log connection strings.
        with psycopg.connect(url(), connect_timeout=10, prepare_threshold=None, sslmode="require" if os.getenv("VERCEL") else "prefer") as connection:
            yield PostgresConnection(connection)
    else:
        if os.getenv("VERCEL"):
            raise RuntimeError("Set TUTOR_DATABASE_URL or DATABASE_URL to a hosted Postgres connection URL.")
        local_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(local_path, timeout=15)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            with connection:
                yield connection
        finally:
            connection.close()


def lock_schema(db):
    if isinstance(db, PostgresConnection):
        db.execute("SELECT pg_advisory_xact_lock(701929410)")


def lock_launch(db, identity):
    if isinstance(db, PostgresConnection):
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(?, 0))", (identity,))
    else:
        db.execute("BEGIN IMMEDIATE")
