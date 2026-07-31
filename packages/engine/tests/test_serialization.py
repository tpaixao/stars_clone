"""Tests for serialization."""

import json
import tempfile
from pathlib import Path


from stars.models.galaxy import Planet
from stars.models.fleet import Fleet, Ship, Waypoint
from stars.models.orders import (
    CreateDesignOrder,
    DeleteDesignOrder,
    MoveOrder,
    SplitFleetOrder,
    PlayerOrders,
)
from stars.engine import shipyard
from stars.engine.game import create_new_game
from stars.engine.scanner import Scanner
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
            waypoints=[Waypoint(x=100, y=100, warp_speed=6), Waypoint(x=120, y=80, warp_speed=4)],
        )

        data = serializer.fleet_to_dict(fleet)
        restored = serializer.dict_to_fleet(data)

        assert restored.id == fleet.id
        assert restored.name == fleet.name
        assert len(restored.ships) == 1
        assert len(restored.waypoints) == 2
        assert restored.waypoints[0].x == 100
        assert restored.waypoints[1].warp_speed == 4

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

    def test_design_roundtrip(self):
        """Compiled designs survive the dict round-trip exactly."""
        serializer = Serializer()
        design = shipyard.compile_design(
            "Sabre MkII",
            shipyard.HULLS[4],
            [2, 6, 7, 10, 13],
            design_id=5,
            owner_id=2,
        )

        data = serializer.design_to_dict(design)
        restored = serializer.dict_to_design(data)

        assert restored == design

    def test_legacy_design_dict_loads_as_aggregates(self):
        """Pre-designer saves (no hull_id) map attack/hit_points onto the
        new beam_attack/armor fields."""
        serializer = Serializer()
        data = {"id": 1, "name": "Old Cruiser", "attack": 60, "hit_points": 400}

        design = serializer.dict_to_design(data)

        assert design.hull_id is None
        assert design.beam_attack == 60
        assert design.armor == 400
        assert design.shields == 0
        assert design.attack == 60  # derived sum still matches

    def test_design_order_roundtrip(self):
        serializer = Serializer()
        orders = PlayerOrders(
            player_id=1,
            turn=3,
            orders=[
                CreateDesignOrder(name="Wasp", hull_id=4, slot_fills=[2, 6, None, 10, 13]),
                DeleteDesignOrder(design_id=9),
            ],
        )

        restored = serializer.dict_to_orders(serializer.orders_to_dict(orders))

        create, delete = restored.orders
        assert isinstance(create, CreateDesignOrder)
        assert create.slot_fills == [2, 6, None, 10, 13]
        assert isinstance(delete, DeleteDesignOrder)
        assert delete.design_id == 9

    def test_orders_roundtrip(self):
        """Test orders serialization/deserialization."""
        serializer = Serializer()
        orders = PlayerOrders(
            player_id=1,
            turn=1,
            orders=[
                MoveOrder(fleet_id=1, waypoints=[Waypoint(x=100, y=50, warp_speed=8)]),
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

    def test_known_enemy_designs_roundtrip(self):
        game = create_new_game(["Alice", "Bob"], "small", seed=42)
        game.players[0].known_enemy_designs = {3, 7}
        serializer = Serializer()

        restored = serializer.dict_to_game(serializer.game_to_dict(game))

        assert restored.players[0].known_enemy_designs == {3, 7}
        assert restored.next_design_id == game.next_design_id

    def test_pre_six_field_save_backfills_research_fields(self):
        # Saves written before energy/biotechnology existed carry 4-field
        # research dicts; loading must backfill the missing fields at 0.
        game = create_new_game(["Alice", "Bob"], "small", seed=42)
        serializer = Serializer()
        data = serializer.game_to_dict(game)
        for pdata in data["players"]:
            for key in ("tech_levels", "research_progress"):
                pdata[key] = {
                    f: v
                    for f, v in pdata[key].items()
                    if f not in ("energy", "biotechnology")
                }

        restored = serializer.dict_to_game(data)

        for player in restored.players:
            assert player.tech_levels["energy"] == 0
            assert player.tech_levels["biotechnology"] == 0
            assert player.research_progress["energy"] == 0
            assert player.research_progress["biotechnology"] == 0

    def test_save_load_orders(self):
        """Test saving and loading orders to file."""
        serializer = Serializer()
        orders = PlayerOrders(
            player_id=1,
            turn=1,
            orders=[MoveOrder(fleet_id=1, waypoints=[Waypoint(x=100, y=50, warp_speed=6)])],
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "orders.json"
            serializer.save_orders(orders, path)

            restored = serializer.load_orders(path)
            assert restored.player_id == 1
            assert len(restored.orders) == 1


class TestDesignFogOfWar:
    """The battle-scan rule in the player view (D3)."""

    def setup_view(self, bob_fleet_near=True, battle_known=False):
        game = create_new_game(["Alice", "Bob"], "small", seed=42)
        alice, bob = game.players
        serializer = Serializer()

        design = shipyard.compile_design(
            "Vendetta",
            shipyard.HULLS[4],
            [1, 5, 5, 10, None],
            design_id=game.allocate_design_id(),
            owner_id=bob.id,
        )
        game.ship_designs[design.id] = design

        if bob_fleet_near:
            home = game.galaxy.get_planet(alice.home_world_id)
            x, y = home.x + 5, home.y
        else:
            x, y = 1.0, 1.0  # far from anything Alice can scan
        game.add_fleet(
            Fleet(
                id=game.allocate_fleet_id(),
                name="Bob's raider",
                owner_id=bob.id,
                x=x,
                y=y,
                ships=[Ship(id=game.allocate_ship_id(), design_id=design.id)],
            )
        )
        if battle_known:
            alice.known_enemy_designs.add(design.id)

        scan = Scanner(game.ship_designs).calculate_visibility(
            game.galaxy, game.fleets, alice
        )
        view = serializer.turn_result_to_dict(game, alice.id, scan)
        entry = next(
            (d for d in view["ship_designs"] if d["id"] == design.id), None
        )
        return view, design, entry

    def test_own_and_shared_designs_fully_visible(self):
        view, design, entry = self.setup_view(bob_fleet_near=False)
        starter = next(d for d in view["ship_designs"] if d["id"] == 1)
        assert starter["name"] == "Pathfinder"
        assert starter["available"] is True
        assert starter["armor"] > 0

    def test_unscanned_enemy_design_absent(self):
        view, design, entry = self.setup_view(bob_fleet_near=False)
        assert entry is None

    def test_scanned_enemy_design_shows_name_and_hull_only(self):
        view, design, entry = self.setup_view(bob_fleet_near=True)
        assert entry is not None
        assert entry["name"] == "Vendetta"
        assert entry["hull_id"] == 4
        assert entry["beam_attack"] == 0
        assert entry["armor"] == 0
        assert entry["cost_resources"] == 0
        assert entry["available"] is False

    def test_battle_known_enemy_design_shows_full_stats(self):
        view, design, entry = self.setup_view(bob_fleet_near=True, battle_known=True)
        assert entry is not None
        assert entry["beam_attack"] == design.beam_attack
        assert entry["armor"] == design.armor
        assert entry["available"] is False

    def test_hull_and_component_catalogs_in_view(self):
        view, design, entry = self.setup_view(bob_fleet_near=False)
        hulls = {h["id"]: h for h in view["hulls"]}
        comps = {c["id"]: c for c in view["components"]}
        assert hulls[1]["available"] is True  # Scout: no tech requirement
        assert hulls[6]["available"] is False  # Cruiser: weap 7 + constr 6
        assert comps[1]["available"] is True  # Settler's Delight
        assert comps[9]["available"] is False  # Heavy Blaster: weap 8
        assert hulls[4]["slots"] == ["engine", "weapon", "weapon", "defense", "general"]
