"""Determinism: same seed + same orders => identical game state."""

import json

from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.orders import MoveOrder, PlayerOrders


def play_turns(seed: int, num_turns: int) -> dict:
    """Create a game and play scripted turns; return final state dict."""
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=seed)
    serializer = Serializer()

    for _ in range(num_turns):
        processor = TurnProcessor(game)
        all_orders = []
        for player in game.players:
            fleets = game.get_player_fleets(player.id)
            orders = []
            for fleet in fleets:
                if not fleet.is_moving():
                    # Deterministic destination derived from fleet id and turn
                    target_x = (fleet.x + 17 * fleet.id + game.turn) % game.galaxy.width
                    target_y = (fleet.y + 29 * fleet.id + game.turn) % game.galaxy.height
                    orders.append(
                        MoveOrder(
                            fleet_id=fleet.id,
                            destination_x=target_x,
                            destination_y=target_y,
                            warp_speed=6,
                        )
                    )
            all_orders.append(
                PlayerOrders(player_id=player.id, turn=game.turn, orders=orders)
            )
        processor.process_full_turn(all_orders)

    return serializer.game_to_dict(game)


class TestDeterminism:
    def test_same_seed_same_game(self):
        state_a = play_turns(seed=42, num_turns=20)
        state_b = play_turns(seed=42, num_turns=20)
        assert json.dumps(state_a, sort_keys=True) == json.dumps(state_b, sort_keys=True)

    def test_different_seeds_differ(self):
        state_a = play_turns(seed=1, num_turns=5)
        state_b = play_turns(seed=2, num_turns=5)
        assert json.dumps(state_a, sort_keys=True) != json.dumps(state_b, sort_keys=True)

    def test_rng_state_survives_serialization(self):
        game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=7)
        game.rng.random()  # advance the stream
        serializer = Serializer()

        data = serializer.game_to_dict(game)
        restored = serializer.dict_to_game(json.loads(json.dumps(data)))

        assert [game.rng.random() for _ in range(5)] == [
            restored.rng.random() for _ in range(5)
        ]
