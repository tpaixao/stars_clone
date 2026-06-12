"""SQLite connection management and schema.

repository.py is the only module that should run SQL queries; this module
owns connections and schema creation. Plain stdlib sqlite3 — the data is a
handful of JSON-blob tables, and this file is the seam for a future
Postgres migration.
"""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL,              -- lobby | active | finished
    current_turn INTEGER NOT NULL,
    num_players INTEGER NOT NULL,
    settings_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
    game_id TEXT NOT NULL,
    player_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    token TEXT UNIQUE,                 -- NULL until a human slot is claimed
    is_ai INTEGER NOT NULL DEFAULT 0,
    is_creator INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (game_id, player_id)
);

CREATE TABLE IF NOT EXISTS game_states (
    game_id TEXT NOT NULL,
    turn INTEGER NOT NULL,
    state_json TEXT NOT NULL,          -- full snapshot at the START of turn
    PRIMARY KEY (game_id, turn)
);

CREATE TABLE IF NOT EXISTS orders (
    game_id TEXT NOT NULL,
    turn INTEGER NOT NULL,
    player_id INTEGER NOT NULL,
    orders_json TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    PRIMARY KEY (game_id, turn, player_id)
);

CREATE TABLE IF NOT EXISTS turn_results (
    game_id TEXT NOT NULL,
    turn INTEGER NOT NULL,
    player_id INTEGER NOT NULL,
    result_json TEXT NOT NULL,
    PRIMARY KEY (game_id, turn, player_id)
);
"""


def connect(path: str) -> sqlite3.Connection:
    """Open a connection (one per request; never shared across threads)."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn

def init_db(path: str) -> None:
    """Create the schema if it does not exist."""
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        conn.commit()
    finally:
        conn.close()
