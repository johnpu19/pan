"""Saves live in SQLite. The browser cookie only holds the save's id."""

import json
import os
import secrets
import sqlite3
from contextlib import closing


def _connect(db_path):
    connection = sqlite3.connect(db_path)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS saves ("
        "id TEXT PRIMARY KEY, player TEXT NOT NULL, message TEXT)"
    )
    return connection


def load_save(db_path, save_id):
    """Returns (player dict, message), or None if there is no such save."""
    with closing(_connect(db_path)) as connection:
        row = connection.execute(
            "SELECT player, message FROM saves WHERE id = ?", (save_id,)
        ).fetchone()
    return (json.loads(row[0]), row[1]) if row else None


def write_save(db_path, save_id, player, message=None):
    with closing(_connect(db_path)) as connection, connection:
        connection.execute(
            "INSERT OR REPLACE INTO saves (id, player, message) VALUES (?, ?, ?)",
            (save_id, json.dumps(player), message),
        )


def clear_message(db_path, save_id):
    with closing(_connect(db_path)) as connection, connection:
        connection.execute("UPDATE saves SET message = NULL WHERE id = ?", (save_id,))


def delete_save(db_path, save_id):
    with closing(_connect(db_path)) as connection, connection:
        connection.execute("DELETE FROM saves WHERE id = ?", (save_id,))


def load_secret_key(instance_path):
    """SECRET_KEY from the environment, or a random key kept outside git."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]

    path = os.path.join(instance_path, "secret_key")
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        with open(path) as f:
            return f.read()

    key = secrets.token_hex(32)
    with os.fdopen(descriptor, "w") as f:
        f.write(key)
    return key
