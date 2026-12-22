"""Versioned self-ratings shared by connected sessions, separate from assessments."""
from typing import Literal
from . import accounts

from fastapi import HTTPException
from pydantic import BaseModel, Field

Level = Literal["not_learnt", "learning", "competent", "mastered"]


class ProgressEdit(BaseModel):
    value: Level
    expected_revision: int = Field(ge=0)


def init(db):
    db.execute("CREATE TABLE IF NOT EXISTS learning_progress (id TEXT PRIMARY KEY, value TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0)")
    db.execute("CREATE TABLE IF NOT EXISTS connected_sessions (connection_id TEXT NOT NULL, context_hash TEXT NOT NULL, session_id TEXT NOT NULL, PRIMARY KEY(connection_id, context_hash))")


def owned(identity):
    return accounts.owner.get() + ":" + identity if accounts.enabled() else identity


def key(session):
    return owned((session.get("integration") or {}).get("connection_id") or "session:" + session["id"])


def read(db, identity, initial="not_learnt"):
    db.execute("INSERT INTO learning_progress (id,value) VALUES (?,?) ON CONFLICT(id) DO NOTHING", (identity, initial))
    row = db.execute("SELECT value,revision FROM learning_progress WHERE id=?", (identity,)).fetchone()
    return {"value": row[0], "revision": row[1]}


def edit(db, identity, body):
    read(db, identity)
    changed = db.execute("UPDATE learning_progress SET value=?, revision=revision+1 WHERE id=? AND revision=?", (body.value, identity, body.expected_revision)).rowcount
    if not changed:
        raise HTTPException(409, "Progress changed in another window. Refresh the rating and choose again.")
    return read(db, identity)
