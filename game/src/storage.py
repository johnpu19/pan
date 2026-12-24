"""Saves live in SQLite. The browser cookie only holds the save's id."""

import json
import os
import secrets
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar


SCHEMA = (
    "CREATE TABLE IF NOT EXISTS saves ("
    "id TEXT PRIMARY KEY, player TEXT NOT NULL, message TEXT)",
    # Append-only: never update or delete events.
    """CREATE TABLE IF NOT EXISTS events (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,
        ts        INTEGER NOT NULL,
        kind      TEXT NOT NULL,
        player_id TEXT,
        city_id   TEXT,
        road_id   TEXT,
        summary   TEXT NOT NULL,
        data      TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS events_city ON events(city_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS events_player ON events(player_id, id)",
    "CREATE INDEX IF NOT EXISTS events_road ON events(road_id, id DESC)",
    # half_points is 1 when half a point is saved up, see world.change_rep.
    """CREATE TABLE IF NOT EXISTS reputation (
        player_id   TEXT NOT NULL,
        city_id     TEXT NOT NULL,
        value       INTEGER NOT NULL DEFAULT 0,
        half_points INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (player_id, city_id)
    )""",
    # Shared by all players, see roads.py.
    """CREATE TABLE IF NOT EXISTS road_state (
        road_id       TEXT PRIMARY KEY,
        danger_offset INTEGER NOT NULL DEFAULT 0,
        updated_at    INTEGER NOT NULL
    )""",
    # Shared by all players, see prices.py.
    """CREATE TABLE IF NOT EXISTS price_state (
        city_id    TEXT NOT NULL,
        good       TEXT NOT NULL,
        pressure   INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (city_id, good)
    )""",
    # Shared by all players, see bandits.py. beaten_at is NULL while at large.
    """CREATE TABLE IF NOT EXISTS bandits (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL,
        road_id     TEXT NOT NULL,
        trait       TEXT NOT NULL,
        appeared_at INTEGER NOT NULL,
        beaten_at   INTEGER
    )""",
    # Players' goods held by a bandit, and goods waiting in a city, see stolen.py.
    """CREATE TABLE IF NOT EXISTS stolen_goods (
        bandit_id INTEGER NOT NULL,
        player_id TEXT NOT NULL,
        good      TEXT NOT NULL,
        quantity  INTEGER NOT NULL,
        PRIMARY KEY (bandit_id, player_id, good)
    )""",
    """CREATE TABLE IF NOT EXISTS waiting_goods (
        city_id   TEXT NOT NULL,
        player_id TEXT NOT NULL,
        good      TEXT NOT NULL,
        quantity  INTEGER NOT NULL,
        PRIMARY KEY (city_id, player_id, good)
    )""",
    # Goods in Aleppo's public warehouse, see warehouse.py.
    """CREATE TABLE IF NOT EXISTS warehouse_goods (
        player_id TEXT NOT NULL,
        good      TEXT NOT NULL,
        quantity  INTEGER NOT NULL,
        PRIMARY KEY (player_id, good)
    )""",
    # The player's own notes in the journal, see journal.py.
    """CREATE TABLE IF NOT EXISTS journal_notes (
        player_id  TEXT NOT NULL,
        event_id   INTEGER NOT NULL,
        note       TEXT NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (player_id, event_id)
    )""",
    # Accepted contracts only, see contracts.py. city_id gave the contract.
    """CREATE TABLE IF NOT EXISTS contracts (
        player_id   TEXT NOT NULL,
        offer_id    TEXT NOT NULL,
        kind        TEXT NOT NULL,
        city_id     TEXT NOT NULL,
        to_city     TEXT,
        good        TEXT,
        quantity    INTEGER NOT NULL,
        bandit_id   INTEGER,
        bandit      TEXT,
        reward      INTEGER NOT NULL,
        days        INTEGER NOT NULL,
        accepted_at INTEGER NOT NULL,
        deadline    INTEGER NOT NULL,
        status      TEXT NOT NULL,
        PRIMARY KEY (player_id, offer_id)
    )""",
    # What the people in people.toml remember, see people.py.
    """CREATE TABLE IF NOT EXISTS people_met (
        player_id TEXT NOT NULL,
        person    TEXT NOT NULL,
        met_at    INTEGER NOT NULL,
        gifts     INTEGER NOT NULL DEFAULT 0,
        last_line TEXT,
        PRIMARY KEY (player_id, person)
    )""",
    # One inn per player, see caravanserai.py. Income is paid up to income_at.
    """CREATE TABLE IF NOT EXISTS caravanserais (
        player_id     TEXT PRIMARY KEY,
        road_id       TEXT NOT NULL,
        built_at      INTEGER NOT NULL,
        income_at     INTEGER NOT NULL,
        guarded_until INTEGER NOT NULL DEFAULT 0,
        storage       TEXT NOT NULL DEFAULT '{}'
    )""",
    """CREATE TABLE IF NOT EXISTS caravanserai_rooms (
        player_id TEXT NOT NULL,
        room      TEXT NOT NULL,
        built_at  INTEGER NOT NULL,
        PRIMARY KEY (player_id, room)
    )""",
    "CREATE INDEX IF NOT EXISTS caravanserais_road ON caravanserais(road_id)",
)

_connection = ContextVar("connection")


@contextmanager
def transaction(db_path):
    """Everything stored inside this block is saved together, or not at all."""
    # isolation_level=None: BEGIN and COMMIT are written out below.
    with closing(sqlite3.connect(db_path, isolation_level=None)) as connection:
        for statement in SCHEMA:
            connection.execute(statement)

        # Taking the write lock first makes a double click wait its turn.
        connection.execute("BEGIN IMMEDIATE")
        token = _connection.set(connection)
        try:
            yield
            connection.execute("COMMIT")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        finally:
            _connection.reset(token)


def execute(sql, parameters=()):
    """Run a statement in the current transaction."""
    return _connection.get().execute(sql, parameters)


def data_folder():
    """The one folder for the database and secret key, for every copy of the game."""
    folder = os.environ.get("CARAVANS_DATA") or os.path.join(
        os.path.expanduser("~"), ".caravans-of-baghdad"
    )
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def load_save(save_id):
    """Returns (player dict, message), or None if there is no such save."""
    row = execute(
        "SELECT player, message FROM saves WHERE id = ?", (save_id,)
    ).fetchone()
    return (json.loads(row[0]), _read_message(row[1])) if row else None


def _read_message(stored):
    """Messages are text, or {"text", "details"} for fights. Old saves hold text."""
    if stored is None:
        return None
    try:
        message = json.loads(stored)
    except ValueError:
        return stored
    return message if isinstance(message, (dict, str)) else stored


def write_save(save_id, player, message=None):
    execute(
        "INSERT INTO saves (id, player, message) VALUES (?, ?, ?) "
        "ON CONFLICT (id) DO UPDATE "
        "SET player = excluded.player, message = excluded.message",
        (save_id, json.dumps(player), None if message is None else json.dumps(message)),
    )


def all_saves():
    """[(save id, player dict, time of their latest event or None)]"""
    rows = execute(
        "SELECT id, player, (SELECT MAX(ts) FROM events WHERE player_id = saves.id) "
        "FROM saves"
    ).fetchall()
    return [(save_id, json.loads(player), ts) for save_id, player, ts in rows]


def clear_message(save_id):
    execute("UPDATE saves SET message = NULL WHERE id = ?", (save_id,))


def delete_save(save_id):
    """Removes the player and all they own. Their events stay as history."""
    execute("DELETE FROM people_met WHERE player_id = ?", (save_id,))
    execute("DELETE FROM contracts WHERE player_id = ?", (save_id,))
    execute("DELETE FROM stolen_goods WHERE player_id = ?", (save_id,))
    execute("DELETE FROM warehouse_goods WHERE player_id = ?", (save_id,))
    execute("DELETE FROM journal_notes WHERE player_id = ?", (save_id,))
    execute("DELETE FROM waiting_goods WHERE player_id = ?", (save_id,))
    execute("DELETE FROM caravanserai_rooms WHERE player_id = ?", (save_id,))
    execute("DELETE FROM caravanserais WHERE player_id = ?", (save_id,))
    execute("DELETE FROM reputation WHERE player_id = ?", (save_id,))
    execute("DELETE FROM saves WHERE id = ?", (save_id,))


def load_secret_key(folder):
    """SECRET_KEY from the environment, or a random key kept outside git."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]

    path = os.path.join(folder, "secret_key")
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        with open(path) as f:
            return f.read()

    key = secrets.token_hex(32)
    with os.fdopen(descriptor, "w") as f:
        f.write(key)
    return key
