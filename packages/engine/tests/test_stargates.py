"""Tests for stargates: production, the gate-jump order, and serialization."""

from stars.engine import economy, rules
from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.fleet import Fleet, Ship, ShipDesign, Waypoint
from stars.models.orders import GateJumpOrder, PlayerOrders, SetProductionOrder
from stars.models.production import ProductionItem


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=1)
    return game, game.players[0]


def two_gates(game, alice):
    """Two alice-owned, gated planets within range."""
    home = game.galaxy.get_planet(alice.home_world_id)
    other = next(p for p in game.galaxy.planets if p.id != home.id)
    other.owner_id = alice.id
    home.has_stargate = True
    other.has_stargate = True
    return home, other


def add_fleet_at(game, owner, x, y):
    design = ShipDesign(
        id=game.allocate_design_id(), name="S", owner_id=None, fuel_capacity=100
    )
    game.ship_designs[design.id] = design
    ship = Ship(id=game.allocate_ship_id(), design_id=design.id, fuel=100)
    fleet = Fleet(
        id=game.allocate_fleet_id(),
        name="Fleet",
        owner_id=owner.id,
        x=x,
        y=y,
        ships=[ship],
    )
    game.add_fleet(fleet)
    return fleet


def stargate_order(planet_id):
    return SetProductionOrder(
        planet_id=planet_id, items=[ProductionItem(item_type="stargate", quantity=1)]
    )


class TestProduction:
    def test_completes_and_sets_flag(self):
        game, alice = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        home.surface_ironium = 100
        home.surface_germanium = 100
        home.production_queue = [ProductionItem(item_type="stargate", quantity=1)]

        economy.process_production(game, home, available=500)

        assert home.has_stargate is True
        assert home.production_queue == []
        assert any(e.kind == "stargate_built" for e in game.events)

    def test_validate_requires_tech(self):
        game, alice = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        alice.tech_levels["propulsion"] = 0
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=game.turn, orders=[stargate_order(home.id)])
        )
        assert not result.order_results[0].success

    def test_validate_rejects_duplicate(self):
        game, alice = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        alice.tech_levels["propulsion"] = 4
        home.has_stargate = True
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=game.turn, orders=[stargate_order(home.id)])
        )
        assert not result.order_results[0].success

    def test_validate_accepts_with_tech(self):
        game, alice = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        alice.tech_levels["propulsion"] = 4
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=game.turn, orders=[stargate_order(home.id)])
        )
        assert result.order_results[0].success


class TestGateJump:
    def _jump(self, game, alice, fleet, target_id):
        return TurnProcessor(game).process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[GateJumpOrder(fleet_id=fleet.id, target_planet_id=target_id)],
            )
        )

    def test_jump_teleports_and_clears_route(self):
        game, alice = make_game()
        home, other = two_gates(game, alice)
        fleet = add_fleet_at(game, alice, home.x, home.y)
        fleet.waypoints = [Waypoint(home.x + 5, home.y, warp_speed=5)]

        result = self._jump(game, alice, fleet, other.id)

        assert result.order_results[0].success
        assert (fleet.x, fleet.y) == (other.x, other.y)
        assert fleet.waypoints == []

    def test_rejects_when_source_not_gated(self):
        game, alice = make_game()
        home, other = two_gates(game, alice)
        home.has_stargate = False
        fleet = add_fleet_at(game, alice, home.x, home.y)
        assert not self._jump(game, alice, fleet, other.id).order_results[0].success

    def test_rejects_when_target_not_owned(self):
        game, alice = make_game()
        home, other = two_gates(game, alice)
        other.owner_id = None
        fleet = add_fleet_at(game, alice, home.x, home.y)
        assert not self._jump(game, alice, fleet, other.id).order_results[0].success

    def test_rejects_out_of_range(self):
        game, alice = make_game()
        home, other = two_gates(game, alice)
        other.x = home.x + rules.STARGATE_RANGE + 10
        other.y = home.y
        fleet = add_fleet_at(game, alice, home.x, home.y)
        assert not self._jump(game, alice, fleet, other.id).order_results[0].success


class TestSerialization:
    def test_planet_stargate_roundtrips(self):
        game, alice = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        home.has_stargate = True

        ser = Serializer()
        restored = ser.dict_to_game(ser.game_to_dict(game))
        assert restored.galaxy.get_planet(home.id).has_stargate is True

    def test_gate_jump_order_roundtrips(self):
        ser = Serializer()
        restored = ser.dict_to_order(
            ser.order_to_dict(GateJumpOrder(fleet_id=3, target_planet_id=9))
        )
        assert restored.fleet_id == 3
        assert restored.target_planet_id == 9
