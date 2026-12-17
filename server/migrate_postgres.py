"""One-time import into an empty hosted tutor database. Never uploads API keys."""
import argparse
from pathlib import Path
import sqlite3
from urllib.parse import quote

from . import database, main

TABLES = {
    "sessions": ("id", "data", "revision"),
    "activity": ("session_id", "seconds"),
    "learning_progress": ("id", "value", "revision"),
    "connected_sessions": ("connection_id", "context_hash", "session_id"),
}


def migrate(source):
    if not database.url():
        raise RuntimeError("Set TUTOR_DATABASE_URL to the destination Postgres URL.")
    source = Path(source).resolve(strict=True)
    main.init_db(seed=False)
    with sqlite3.connect("file:" + quote(source.as_posix(), safe="/: ") + "?mode=ro", uri=True) as old, main.connect() as target:
        database.lock_schema(target)
        if any(target.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in TABLES):
            raise RuntimeError("Destination is not empty. Use a new empty tutor database; existing data was not overwritten.")
        old.execute("BEGIN")
        counts = {}
        for table, columns in TABLES.items():
            exists = old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            rows = old.execute(f"SELECT {','.join(columns)} FROM {table}").fetchall() if exists else []
            for row in rows:
                target.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", row)
            counts[table] = len(rows)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Path to your local tutor SQLite database")
    args = parser.parse_args()
    print("Imported row counts:", migrate(args.source))
