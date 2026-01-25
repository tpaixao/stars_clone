"""Tests for serialization."""

import json
import tempfile
from pathlib import Path

import pytest

from stars.models.galaxy import Galaxy, Planet
from stars.models.fleet import Fleet, Ship, ShipDesign
from stars.models.player import Player, Race
from stars.models.orders import MoveOrder, SplitFleetOrder, PlayerOrders
from stars.engine.game import GameState, create_new_game
from stars.io.serializer import Serializer


class TestSerializer:
    """Tests for JSON serialization."""

    def test_planet_roundtrip(self):
        """Test planet serialization/deserialization."""
        serializer = Serializer()
        planet = Planet(
            id=1, name="Test", x=10.5, y=20.5,
            gravity=60, temperature=40, radiation=50,
            ironium=80, boranium=70, germanium=60,
            owner_id=1, population=1000,
        )

        data = serializer.planet_to_dict(planet)
        restored = serializer.dict_to_planet(data)

        assert restored.id == planet.id
        assert restored.name == planet.name
        assert restored.x == planet.x
        assert restored.y == planet.y
        assert restored.owner_id == planet.owner_id

    def test_fleet_roundtrip(self):
        """Test fleet serialization/deserialization."""
        serializer = Serializer()
        ships = [Ship(id=1, design_id=1, fuel=80)]
        fleet = Fleet(
            id=1, name="Test Fleet", owner_id=1,
            x=50, y=50, ships=ships,
            destination_x=100, destination_y=100, warp_speed=6,
        )

        data = serializer.fleet_to_dict(fleet)
        restored = serializer.dict_to_fleet(data)

        assert restored.id == fleet.id
        assert restored.name == fleet.name
        assert len(restored.ships) == 1
        assert restored.destination_x == 100

    def test_game_state_roundtrip(self):
        """Test full game state serialization."""
        game = create_new_game(["Alice", "Bob"], "small", seed=42)
        serializer = Serializer()

        data = serializer.game_to_dict(game)
        restored = serializer.dict_to_game(data)

        assert restored.turn == game.turn
        assert len(restored.players) == len(game.players)
        assert len(restored.fleets) == len(game.fleets)
        assert len(restored.galaxy.planets) == len(game.galaxy.planets)

    def test_orders_roundtrip(self):
        """Test orders serialization/deserialization."""
        serializer = Serializer()
        orders = PlayerOrders(
            player_id=1,
            turn=1,
            orders=[
                MoveOrder(fleet_id=1, destination_x=100, destination_y=50, warp_speed=8),
                SplitFleetOrder(fleet_id=2, ship_ids=[1, 2], new_fleet_name="New"),
            ],
        )

        data = serializer.orders_to_dict(orders)
        restored = serializer.dict_to_orders(data)

        assert restored.player_id == 1
        assert restored.turn == 1
        assert len(restored.orders) == 2
        assert isinstance(restored.orders[0], MoveOrder)
        assert isinstance(restored.orders[1], SplitFleetOrder)

    def test_save_load_game(self):
        """Test saving and loading game to file."""
        game = create_new_game(["Alice", "Bob"], "small", seed=42)
        serializer = Serializer()

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "test_game.json"
            serializer.save_game(game, path)

            # Verify file exists and is valid JSON
            assert path.exists()
            with open(path) as f:
                data = json.load(f)
            assert "turn" in data
            assert "galaxy" in data

            # Load and verify
            restored = serializer.load_game(path)
            assert restored.turn == game.turn
            assert restored.players[0].name == "Alice"

    def test_save_load_orders(self):
        """Test saving and loading orders to file."""
        serializer = Serializer()
        orders = PlayerOrders(
            player_id=1,
            turn=1,
            orders=[MoveOrder(fleet_id=1, destination_x=100, destination_y=50, warp_speed=6)],
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "orders.json"
            serializer.save_orders(orders, path)

            restored = serializer.load_orders(path)
            assert restored.player_id == 1
            assert len(restored.orders) == 1
