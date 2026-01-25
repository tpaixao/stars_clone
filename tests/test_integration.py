"""Integration tests for Stars! clone."""

import json
import tempfile
from pathlib import Path

import pytest

from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.engine.scanner import Scanner
from stars.io.serializer import Serializer
from stars.models.orders import MoveOrder, PlayerOrders


class TestFullGameFlow:
    """Integration tests for complete game flow."""

    def test_new_game_move_process_turn(self):
        """Test: Generate game -> Submit move order -> Process turn -> Verify movement."""
        # Step 1: Create a new game
        game = create_new_game(
            player_names=["Alice", "Bob"],
            galaxy_size="small",
            seed=42,
        )

        assert game.turn == 1
        assert len(game.players) == 2
        assert len(game.fleets) == 2

        # Get Alice's fleet
        alice = game.players[0]
        alice_fleet = next(f for f in game.fleets if f.owner_id == alice.id)
        initial_x, initial_y = alice_fleet.x, alice_fleet.y

        # Step 2: Submit a move order for Alice
        destination_x = initial_x + 5  # Move 5 LY
        destination_y = initial_y

        alice_orders = PlayerOrders(
            player_id=alice.id,
            turn=1,
            orders=[
                MoveOrder(
                    fleet_id=alice_fleet.id,
                    destination_x=destination_x,
                    destination_y=destination_y,
                    warp_speed=6,
                ),
            ],
        )

        # Bob submits no orders
        bob = game.players[1]
        bob_orders = PlayerOrders(player_id=bob.id, turn=1, orders=[])

        # Step 3: Process the turn
        processor = TurnProcessor(game)
        results = processor.process_full_turn([alice_orders, bob_orders])

        # Verify Alice's order was successful
        alice_result = next(r for r in results if r.player_id == alice.id)
        assert len(alice_result.order_results) == 1
        assert alice_result.order_results[0].success

        # Step 4: Verify fleet moved
        assert alice_fleet.x == destination_x
        assert alice_fleet.y == destination_y
        assert game.turn == 2  # Turn advanced

    def test_file_based_game_flow(self):
        """Test complete game flow using JSON files."""
        serializer = Serializer()

        with tempfile.TemporaryDirectory() as tmpdir:
            game_dir = Path(tmpdir)
            game_path = game_dir / "game.json"

            # Step 1: Create and save new game
            game = create_new_game(["Alice", "Bob"], "small", seed=42)
            serializer.save_game(game, game_path)

            # Generate initial turn files
            scanner = Scanner(game.ship_designs)
            for player in game.players:
                scan_result = scanner.calculate_visibility(
                    game.galaxy, game.fleets, player
                )
                turn_path = game_dir / f"player_{player.id}_turn_{game.turn}.json"
                serializer.save_turn_result(game, player.id, scan_result, turn_path)

            # Step 2: Load game and create orders
            loaded_game = serializer.load_game(game_path)
            alice = loaded_game.players[0]
            alice_fleet = next(f for f in loaded_game.fleets if f.owner_id == alice.id)

            orders = PlayerOrders(
                player_id=alice.id,
                turn=loaded_game.turn,
                orders=[
                    MoveOrder(
                        fleet_id=alice_fleet.id,
                        destination_x=alice_fleet.x + 3,
                        destination_y=alice_fleet.y,
                        warp_speed=6,
                    ),
                ],
            )
            orders_path = game_dir / f"player_{alice.id}_orders.json"
            serializer.save_orders(orders, orders_path)

            # Step 3: Process turn (simulating what CLI does)
            all_orders = [serializer.load_orders(orders_path)]
            # Add empty orders for Bob
            all_orders.append(PlayerOrders(player_id=2, turn=loaded_game.turn, orders=[]))

            processor = TurnProcessor(loaded_game)
            results = processor.process_full_turn(all_orders)

            # Save updated state
            serializer.save_game(loaded_game, game_path)

            # Generate new turn files
            for player in loaded_game.players:
                scan_result = scanner.calculate_visibility(
                    loaded_game.galaxy, loaded_game.fleets, player
                )
                turn_path = game_dir / f"player_{player.id}_turn_{loaded_game.turn}.json"
                serializer.save_turn_result(loaded_game, player.id, scan_result, turn_path)

            # Step 4: Verify files exist and contain correct data
            assert (game_dir / "player_1_turn_2.json").exists()
            assert (game_dir / "player_2_turn_2.json").exists()

            with open(game_dir / "player_1_turn_2.json") as f:
                turn_data = json.load(f)

            assert turn_data["turn"] == 2
            assert turn_data["player_id"] == 1
            assert len(turn_data["my_fleets"]) == 1

    def test_multi_turn_exploration(self):
        """Test exploring across multiple turns."""
        game = create_new_game(["Explorer"], "small", seed=42)

        player = game.players[0]
        fleet = game.fleets[0]
        scanner = Scanner(game.ship_designs)

        # Record initially visible planets
        initial_scan = scanner.calculate_visibility(game.galaxy, game.fleets, player)
        initial_visible = len(initial_scan.visible_planets)

        # Move fleet to explore new areas over 5 turns
        processor = TurnProcessor(game)
        for _ in range(5):
            # Move toward center of galaxy
            center_x, center_y = game.galaxy.width / 2, game.galaxy.height / 2
            dx = center_x - fleet.x
            dy = center_y - fleet.y
            distance = (dx**2 + dy**2) ** 0.5

            orders_list = []
            if distance > 0.1:  # Small threshold to avoid floating point issues
                # Normalize and scale to 6 LY (warp 6)
                scale = min(6, distance) / distance
                dest_x = fleet.x + dx * scale
                dest_y = fleet.y + dy * scale

                orders_list.append(MoveOrder(
                    fleet_id=fleet.id,
                    destination_x=dest_x,
                    destination_y=dest_y,
                    warp_speed=6,
                ))

            orders = PlayerOrders(
                player_id=player.id,
                turn=game.turn,
                orders=orders_list,
            )
            processor.process_full_turn([orders])

        # Check we've discovered more planets
        final_scan = scanner.calculate_visibility(game.galaxy, game.fleets, player)
        # We should have discovered at least some new planets (or same if already at center)
        assert len(final_scan.visible_planets) >= initial_visible
        assert game.turn == 6
