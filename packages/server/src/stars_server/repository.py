"""Data access layer: the only module that speaks SQL.

All functions take an open connection; transactions are managed by the
caller (service layer).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- games ---

def create_game(
    conn: sqlite3.Connection,
    game_id: str,
    name: str,
    status: str,
    num_players: int,
    settings: Dict[str, Any],
) -> None:
    conn.execute(
        "INSERT INTO games (id, name, status, current_turn, num_players, settings_json, created_at)"
        " VALUES (?, ?, ?, 1, ?, ?, ?)",
        (game_id, name, status, num_players, json.dumps(settings), _now()),
    )


def get_game(conn: sqlite3.Connection, game_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()


def list_games(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM games ORDER BY created_at DESC"
    ).fetchall()


def set_game_status(conn: sqlite3.Connection, game_id: str, status: str) -> None:
    conn.execute("UPDATE games SET status = ? WHERE id = ?", (status, game_id))


def delete_game(conn: sqlite3.Connection, game_id: str) -> None:
    """Remove a game and all rows that reference it across every table."""
    for table in ("turn_results", "orders", "game_states", "players"):
        conn.execute(f"DELETE FROM {table} WHERE game_id = ?", (game_id,))
    conn.execute("DELETE FROM games WHERE id = ?", (game_id,))


def set_current_turn(conn: sqlite3.Connection, game_id: str, turn: int) -> None:
    conn.execute("UPDATE games SET current_turn = ? WHERE id = ?", (turn, game_id))


# --- players ---

def add_player(
    conn: sqlite3.Connection,
    game_id: str,
    player_id: int,
    name: str,
    token: Optional[str],
    is_ai: bool,
    is_creator: bool = False,
) -> None:
    conn.execute(
        "INSERT INTO players (game_id, player_id, name, token, is_ai, is_creator)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (game_id, player_id, name, token, int(is_ai), int(is_creator)),
    )


def get_players(conn: sqlite3.Connection, game_id: str) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM players WHERE game_id = ? ORDER BY player_id", (game_id,)
    ).fetchall()


def get_player_by_token(
    conn: sqlite3.Connection, game_id: str, token: str
) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM players WHERE game_id = ? AND token = ?", (game_id, token)
    ).fetchone()


def claim_open_slot(
    conn: sqlite3.Connection, game_id: str, token: str, name: Optional[str]
) -> Optional[sqlite3.Row]:
    """Claim the lowest open human slot; returns the claimed row or None."""
    row = conn.execute(
        "SELECT * FROM players WHERE game_id = ? AND is_ai = 0 AND token IS NULL"
        " ORDER BY player_id LIMIT 1",
        (game_id,),
    ).fetchone()
    if row is None:
        return None
    conn.execute(
        "UPDATE players SET token = ?, name = COALESCE(?, name)"
        " WHERE game_id = ? AND player_id = ?",
        (token, name, game_id, row["player_id"]),
    )
    return conn.execute(
        "SELECT * FROM players WHERE game_id = ? AND player_id = ?",
        (game_id, row["player_id"]),
    ).fetchone()


def count_unclaimed_slots(conn: sqlite3.Connection, game_id: str) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM players WHERE game_id = ? AND is_ai = 0 AND token IS NULL",
        (game_id,),
    ).fetchone()[0]


# --- game states ---

def save_state(
    conn: sqlite3.Connection, game_id: str, turn: int, state: Dict[str, Any]
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO game_states (game_id, turn, state_json) VALUES (?, ?, ?)",
        (game_id, turn, json.dumps(state)),
    )


def load_state(
    conn: sqlite3.Connection, game_id: str, turn: int
) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT state_json FROM game_states WHERE game_id = ? AND turn = ?",
        (game_id, turn),
    ).fetchone()
    return json.loads(row["state_json"]) if row else None


# --- orders ---

def save_orders(
    conn: sqlite3.Connection,
    game_id: str,
    turn: int,
    player_id: int,
    orders: Dict[str, Any],
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO orders (game_id, turn, player_id, orders_json, submitted_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (game_id, turn, player_id, json.dumps(orders), _now()),
    )


def get_orders(
    conn: sqlite3.Connection, game_id: str, turn: int, player_id: int
) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT orders_json FROM orders WHERE game_id = ? AND turn = ? AND player_id = ?",
        (game_id, turn, player_id),
    ).fetchone()
    return json.loads(row["orders_json"]) if row else None


def get_submitted_player_ids(
    conn: sqlite3.Connection, game_id: str, turn: int
) -> List[int]:
    rows = conn.execute(
        "SELECT player_id FROM orders WHERE game_id = ? AND turn = ?",
        (game_id, turn),
    ).fetchall()
    return [r["player_id"] for r in rows]


# --- turn results ---

def save_turn_result(
    conn: sqlite3.Connection,
    game_id: str,
    turn: int,
    player_id: int,
    result: Dict[str, Any],
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO turn_results (game_id, turn, player_id, result_json)"
        " VALUES (?, ?, ?, ?)",
        (game_id, turn, player_id, json.dumps(result)),
    )


def load_turn_result(
    conn: sqlite3.Connection, game_id: str, turn: int, player_id: int
) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT result_json FROM turn_results WHERE game_id = ? AND turn = ? AND player_id = ?",
        (game_id, turn, player_id),
    ).fetchone()
    return json.loads(row["result_json"]) if row else None
