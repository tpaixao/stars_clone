"""Tests for game engine."""

import pytest

from stars.models.galaxy import Galaxy, Planet
from stars.models.fleet import Fleet, Ship, ShipDesign, Waypoint
from stars.models.player import Player, Race
from stars.models.orders import MoveOrder, PlayerOrders
from stars.engine.game import GameState, create_new_game
from stars.engine.generator import GalaxyGenerator
from stars.engine.scanner import Scanner
from stars.engine.turn import TurnProcessor


class TestGalaxyGenerator:
    """Tests for galaxy generation."""

    def test_generate_galaxy(self):
        """Test galaxy generation."""
        gen = GalaxyGenerator(seed=42)
        galaxy = gen.generate_galaxy(width=100, height=100, num_planets=10)

        assert galaxy.width == 100
        assert galaxy.height == 100
        assert len(galaxy.planets) == 10

        # Check planets are within bounds
        for planet in galaxy.planets:
            assert 0 < planet.x < 100
            assert 0 < planet.y < 100

    def test_planet_names_unique(self):
        """Test that generated planet names are unique."""
        gen = GalaxyGenerator(seed=42)
        galaxy = gen.generate_galaxy(num_planets=20)

        names = [p.name for p in galaxy.planets]
        assert len(names) == len(set(names))

    def test_homeworld_assignment(self):
        """Test homeworld assignment."""
        gen = GalaxyGenerator(seed=42)
        galaxy = gen.generate_galaxy(num_planets=20)

        players = [
            Player(id=1, name="P1", race=gen.create_default_race("Race1")),
            Player(id=2, name="P2", race=gen.create_default_race("Race2")),
        ]

        assigned = gen.assign_homeworlds(galaxy, players)

        assert len(assigned) == 2
        assert players[0].home_world_id is not None
        assert players[1].home_world_id is not None
        assert players[0].home_world_id != players[1].home_world_id


class TestScanner:
    """Tests for visibility/scanning."""

    def test_owned_planets_visible(self):
        """Test that owned planets are always visible."""
        planet = Planet(
            id=1, name="Home", x=50, y=50, owner_id=1,
            gravity=50, temperature=50, radiation=50,
            ironium=50, boranium=50, germanium=50,
            population=1000,
        )
        galaxy = Galaxy(width=100, height=100, planets=[planet])

        race = Race(name="Test")
        player = Player(id=1, name="Test", race=race)

        scanner = Scanner({})
        result = scanner.calculate_visibility(galaxy, [], player)

        assert len(result.visible_planets) == 1
        assert result.visible_planets[0].id == 1

    def test_fleet_scans_planets(self):
        """Test that fleets can scan nearby planets."""
        planets = [
            Planet(id=1, name="Near", x=55, y=50, gravity=50, temperature=50,
                   radiation=50, ironium=50, boranium=50, germanium=50),
            Planet(id=2, name="Far", x=200, y=200, gravity=50, temperature=50,
                   radiation=50, ironium=50, boranium=50, germanium=50),
        ]
        galaxy = Galaxy(width=300, height=300, planets=planets)

        design = ShipDesign(
            id=1,
            name="Scout",
            scanner_range=50,
            mass=100,
            fuel_usage=(10, 25, 45, 70, 100, 140, 200, 280, 380, 500),
        )
        ship = Ship(id=1, design_id=1)
        fleet = Fleet(id=1, name="Scout", owner_id=1, x=50, y=50, ships=[ship])

        race = Race(name="Test")
        player = Player(id=1, name="Test", race=race)

        scanner = Scanner({1: design})
        result = scanner.calculate_visibility(galaxy, [fleet], player)

        # Should see near planet but not far
        visible_ids = {p.id for p in result.visible_planets}
        assert 1 in visible_ids
        assert 2 not in visible_ids


class TestTurnProcessor:
    """Tests for turn processing."""

    def create_test_game(self) -> GameState:
        """Create a simple test game state."""
        planet = Planet(
            id=1, name="Home", x=50, y=50, owner_id=1,
            gravity=50, temperature=50, radiation=50,
            ironium=50, boranium=50, germanium=50,
            population=1000,
        )
        galaxy = Galaxy(width=200, height=200, planets=[planet])

        race = Race(name="Test")
        player = Player(id=1, name="Test", race=race, home_world_id=1)

        design = ShipDesign(
            id=1,
            name="Scout",
            scanner_range=50,
            mass=100,
            fuel_usage=(10, 25, 45, 70, 100, 140, 200, 280, 380, 500),
        )
        ship = Ship(id=1, design_id=1, fuel=100)
        fleet = Fleet(id=1, name="Scout", owner_id=1, x=50, y=50, ships=[ship])

        return GameState(
            turn=1,
            galaxy=galaxy,
            players=[player],
            fleets=[fleet],
            ship_designs={1: design},
            next_fleet_id=2,
            next_ship_id=2,
        )

    def test_move_order_validation(self):
        """Test move order validation."""
        game = self.create_test_game()
        processor = TurnProcessor(game)

        # Valid order
        order = MoveOrder(fleet_id=1, waypoints=[Waypoint(x=100, y=100, warp_speed=6)])
        assert processor.validate_move_order(order, 1) is None

        # Invalid - wrong owner
        assert processor.validate_move_order(order, 2) is not None

        # Invalid - fleet not found
        order2 = MoveOrder(fleet_id=999, waypoints=[Waypoint(x=100, y=100, warp_speed=6)])
        assert processor.validate_move_order(order2, 1) is not None

    def test_empty_move_order_cancels_the_route(self):
        """A move order with no waypoints stops a fleet already underway."""
        game = self.create_test_game()
        processor = TurnProcessor(game)

        fleet = game.fleets[0]
        fleet.waypoints = [Waypoint(x=150, y=50, warp_speed=5)]

        order = MoveOrder(fleet_id=fleet.id, waypoints=[])
        assert processor.validate_move_order(order, 1) is None

        processor.execute_move_order(order)
        assert fleet.waypoints == []

        processor.process_movement()
        assert (fleet.x, fleet.y) == (50, 50)  # held position

    def test_fleet_movement(self):
        """Test that fleets move correctly."""
        game = self.create_test_game()
        processor = TurnProcessor(game)

        # Set destination
        fleet = game.fleets[0]
        fleet.waypoints = [Waypoint(x=56, y=50, warp_speed=6)]  # 6 LY away

        initial_fuel = fleet.get_total_fuel()
        processor.process_movement()

        assert fleet.x == 56
        assert fleet.y == 50
        assert not fleet.is_moving()  # Arrived
        assert fleet.get_total_fuel() < initial_fuel  # Fuel consumed

    def test_warp_squared_speed(self):
        """A fleet covers warp² LY per turn."""
        game = self.create_test_game()
        processor = TurnProcessor(game)

        fleet = game.fleets[0]
        fleet.waypoints = [Waypoint(x=150, y=50, warp_speed=5)]  # 100 LY away

        processor.process_movement()
        assert fleet.x == pytest.approx(75)  # 25 LY covered
        assert fleet.y == 50

    def test_multi_waypoint_continues_through_taskless_waypoints(self):
        """Turn-time left after a taskless waypoint flows into the next leg."""
        game = self.create_test_game()
        processor = TurnProcessor(game)

        fleet = game.fleets[0]
        fleet.waypoints = [
            Waypoint(x=53, y=50, warp_speed=3),  # 3 LY at 9 LY/turn
            Waypoint(x=53, y=53, warp_speed=3),  # 3 more
        ]

        # Both waypoints fit in one turn's travel; the route completes.
        processor.process_movement()
        assert (fleet.x, fleet.y) == (53, 53)
        assert not fleet.is_moving()

    def test_multi_waypoint_time_budget_spans_turns(self):
        """A route longer than one turn's travel picks up where it left off."""
        game = self.create_test_game()
        processor = TurnProcessor(game)

        fleet = game.fleets[0]
        fleet.waypoints = [
            Waypoint(x=53, y=50, warp_speed=2),  # 3 LY at 4 LY/turn -> t=0.75
            Waypoint(x=53, y=53, warp_speed=2),  # 1 LY more this turn
        ]

        # Turn 1: reach the first waypoint, then 1 LY down the second leg
        processor.process_movement()
        assert (fleet.x, fleet.y) == (53, 51)
        assert len(fleet.waypoints) == 1

        # Turn 2: finish the route
        processor.process_movement()
        assert (fleet.x, fleet.y) == (53, 53)
        assert not fleet.is_moving()

    def test_full_turn_processing(self):
        """Test complete turn processing."""
        game = self.create_test_game()
        processor = TurnProcessor(game)

        orders = PlayerOrders(
            player_id=1,
            turn=1,
            orders=[
                MoveOrder(fleet_id=1, waypoints=[Waypoint(x=100, y=100, warp_speed=6)]),
            ],
        )

        results = processor.process_full_turn([orders])

        assert len(results) == 1
        assert results[0].player_id == 1
        assert results[0].order_results[0].success
        assert game.turn == 2  # Turn advanced


class TestCreateNewGame:
    """Tests for new game creation."""

    def test_create_new_game(self):
        """Test creating a new game."""
        game = create_new_game(
            player_names=["Alice", "Bob"],
            galaxy_size="small",
            seed=42,
        )

        assert game.turn == 1
        assert len(game.players) == 2
        assert game.players[0].name == "Alice"
        assert game.players[1].name == "Bob"
        assert len(game.fleets) == 2  # One scout per player
        assert all(p.home_world_id is not None for p in game.players)
