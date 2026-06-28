"""Engine-level bot self-play harness.

Runs N scripted bots against each other in memory (no server), using the
same JSON view/orders contract the server exposes. Useful for balance
passes and as an end-to-end proof that the gameplay loop works.

Usage: uv run python -m stars_bot.selfplay --turns 100 --seed 42
"""

from __future__ import annotations

import argparse
from typing import Optional

from stars.engine.game import GameState, create_new_game
from stars.engine.scanner import Scanner
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer

from .bot import compute_orders


def build_view(game: GameState, player_id: int, serializer: Serializer) -> dict:
    """Same fog-filtered view the server serves over HTTP."""
    scanner = Scanner(game.ship_designs)
    player = game.get_player(player_id)
    scan = scanner.calculate_visibility(game.galaxy, game.fleets, player, game.minefields)
    events = [
        e for e in game.events if e.player_id is None or e.player_id == player_id
    ]
    return serializer.turn_result_to_dict(game, player_id, scan, events=events)


def play(
    num_players: int = 2,
    galaxy_size: str = "small",
    seed: Optional[int] = 42,
    max_turns: int = 100,
    verbose: bool = True,
) -> GameState:
    game = create_new_game(
        [f"Bot {i + 1}" for i in range(num_players)],
        galaxy_size=galaxy_size,
        seed=seed,
    )
    serializer = Serializer()

    for _ in range(max_turns):
        all_orders = []
        for player in game.players:
            if player.eliminated:
                continue
            view = build_view(game, player.id, serializer)
            orders_doc = compute_orders(view)
            orders_doc["player_id"] = player.id
            all_orders.append(serializer.dict_to_orders(orders_doc))

        TurnProcessor(game).process_full_turn(all_orders)

        if verbose and (game.turn % 10 == 0 or game.status == "finished"):
            summary = ", ".join(
                f"{p.name}: {sum(1 for pl in game.galaxy.planets if pl.owner_id == p.id)} planets"
                f" ({'out' if p.eliminated else 'in'})"
                for p in game.players
            )
            print(f"Turn {game.turn}: {summary}")

        if game.status == "finished":
            break

    if verbose:
        if game.status == "finished":
            winner = game.get_player(game.winner_id)
            print(f"Game over on turn {game.turn}: {winner.name} wins!")
        else:
            print(f"Stopped after {max_turns} turns without a winner.")
    return game


def main() -> None:
    parser = argparse.ArgumentParser(description="Bot self-play")
    parser.add_argument("--players", type=int, default=2)
    parser.add_argument("--size", default="small", choices=["small", "medium", "large"])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--turns", type=int, default=100)
    args = parser.parse_args()
    play(args.players, args.size, args.seed, args.turns)


if __name__ == "__main__":
    main()
