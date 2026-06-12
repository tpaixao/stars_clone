"""HTTP bot runner: plays a game on a remote server as a normal client.

Proves the AI-as-client architecture end to end — the bot only ever talks
to the public REST API.

Usage:
    uv run python -m stars_bot.http_runner --server http://localhost:8000 \
        --game <game_id> --token <player_token>
"""

from __future__ import annotations

import argparse
import time

import httpx

from .bot import compute_orders


def play_via_http(
    server: str,
    game_id: str,
    token: str,
    poll_seconds: float = 2.0,
    max_polls: int = 10_000,
    client: httpx.Client | None = None,
) -> None:
    """Play as one player until the game finishes.

    `client` is injectable for tests (e.g. an httpx client wired to an ASGI
    transport); by default a real HTTP client is created.
    """
    headers = {"Authorization": f"Bearer {token}"}
    base = f"{server.rstrip('/')}/api/games/{game_id}"

    with client or httpx.Client(timeout=30) as client:
        me = None
        for _ in range(max_polls):
            meta = client.get(base).json()
            if meta["status"] == "finished":
                print(f"Game finished on turn {meta['current_turn']}.")
                return
            if meta["status"] == "lobby":
                time.sleep(poll_seconds)
                continue

            if me is None:
                view = client.get(f"{base}/view", headers=headers).json()
                me = view["player_id"]

            mine = next(p for p in meta["players"] if p["player_id"] == me)
            if mine["submitted"]:
                time.sleep(poll_seconds)
                continue

            view = client.get(f"{base}/view", headers=headers).json()
            orders = compute_orders(view)
            resp = client.put(f"{base}/orders", headers=headers, json=orders)
            if resp.status_code != 200:
                # Never wedge the game: fall back to passing the turn
                client.put(
                    f"{base}/orders",
                    headers=headers,
                    json={"turn": view["turn"], "orders": []},
                )
            print(f"Submitted orders for turn {view['turn']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="HTTP bot runner")
    parser.add_argument("--server", default="http://localhost:8000")
    parser.add_argument("--game", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--poll", type=float, default=2.0)
    args = parser.parse_args()
    play_via_http(args.server, args.game, args.token, args.poll)


if __name__ == "__main__":
    main()
