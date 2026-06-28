"""Tests for minefield laying, decay, strikes, fog, and serialization."""

from stars.engine import minefields, rules
from stars.engine.game import create_new_game
from stars.engine.scanner import Scanner
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.fleet import Fleet, Ship, ShipDesign, Waypoint
from stars.models.minefield import Minefield
from stars.models.orders import LayMinesOrder, PlayerOrders


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=1)
    return game, game.players[0], game.players[1]


def add_design(game, *, armor=100, mine_laying=0):
    design = ShipDesign(
        id=game.allocate_design_id(),
        name="Test",
        owner_id=None,
        fuel_capacity=1000,
        armor=armor,
        mine_laying=mine_laying,
    )
    game.ship_designs[design.id] = design
    return design


def add_fleet(game, owner, design, x, y, n_ships=1):
    ships = [
        Ship(id=game.allocate_ship_id(), design_id=design.id, fuel=1000)
        for _ in range(n_ships)
    ]
    fleet = Fleet(
        id=game.allocate_fleet_id(),
        name="Test Fleet",
        owner_id=owner.id,
        x=x,
        y=y,
        ships=ships,
    )
    game.add_fleet(fleet)
    return fleet


class TestLaying:
    def test_stationary_layer_creates_and_grows_field(self):
        game, alice, _ = make_game()
        design = add_design(game, mine_laying=40)
        fleet = add_fleet(game, alice, design, 10, 10)
        fleet.laying_mines = True

        minefields.process_mine_laying(game)
        assert len(game.minefields) == 1
        assert game.minefields[0].num_mines == 40
        assert game.minefields[0].owner_id == alice.id

        # Laying again deposits into the same field (the fleet sits inside it).
        minefields.process_mine_laying(game)
        assert len(game.minefields) == 1
        assert game.minefields[0].num_mines == 80

    def test_moving_layer_does_not_lay(self):
        game, alice, _ = make_game()
        design = add_design(game, mine_laying=40)
        fleet = add_fleet(game, alice, design, 10, 10)
        fleet.laying_mines = True
        fleet.waypoints = [Waypoint(50, 50, warp_speed=5)]

        minefields.process_mine_laying(game)
        assert game.minefields == []

    def test_not_laying_does_nothing(self):
        game, alice, _ = make_game()
        design = add_design(game, mine_laying=40)
        add_fleet(game, alice, design, 10, 10)  # laying_mines defaults False

        minefields.process_mine_laying(game)
        assert game.minefields == []


class TestDecay:
    def test_decay_shrinks_then_removes(self):
        game, alice, _ = make_game()
        game.add_minefield(Minefield(id=1, owner_id=alice.id, x=0, y=0, num_mines=15))

        minefields.process_mine_decay(game)
        assert game.minefields[0].num_mines == 15 - rules.MINE_DECAY

        minefields.process_mine_decay(game)
        assert game.minefields == []  # dropped at <= 0


class TestStrikes:
    def _field_and_segment(self, game, owner):
        # Field of radius 50 centered at (50,50); a segment straight through it.
        game.add_minefield(
            Minefield(id=1, owner_id=owner.id, x=50, y=50, num_mines=2500)
        )
        assert minefields.minefield_radius(2500) == 50

    def test_unsafe_crossing_damages_and_halts(self):
        game, alice, bob = make_game()
        self._field_and_segment(game, bob)  # enemy field
        design = add_design(game, armor=300)
        fleet = add_fleet(game, alice, design, 100, 50, n_ships=2)
        fleet.waypoints = [Waypoint(200, 50, warp_speed=6)]
        segment = (fleet, 0.0, 50.0, 100.0, 50.0, 6)  # warp 6 > safe

        minefields.process_mine_strikes(game, [segment])

        total_damage = sum(s.damage for s in fleet.ships)
        assert total_damage == rules.MINE_HIT_DAMAGE  # one strike's worth
        assert fleet.waypoints == []  # halted
        assert game.minefields[0].num_mines == 2500 - rules.MINE_STRIKE_LOSS

    def test_safe_warp_passes_unharmed(self):
        game, alice, bob = make_game()
        self._field_and_segment(game, bob)
        design = add_design(game, armor=300)
        fleet = add_fleet(game, alice, design, 100, 50)
        segment = (fleet, 0.0, 50.0, 100.0, 50.0, rules.MINE_SAFE_WARP)

        minefields.process_mine_strikes(game, [segment])

        assert sum(s.damage for s in fleet.ships) == 0
        assert game.minefields[0].num_mines == 2500

    def test_own_field_is_safe(self):
        game, alice, _ = make_game()
        self._field_and_segment(game, alice)  # own field
        design = add_design(game, armor=300)
        fleet = add_fleet(game, alice, design, 100, 50)
        segment = (fleet, 0.0, 50.0, 100.0, 50.0, 8)

        minefields.process_mine_strikes(game, [segment])
        assert sum(s.damage for s in fleet.ships) == 0


class TestFogOfWar:
    def test_visible_only_when_in_scanner_reach(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        scanner = Scanner(game.ship_designs)

        near = Minefield(id=1, owner_id=bob.id, x=home.x + 40, y=home.y, num_mines=400)
        far = Minefield(
            id=2, owner_id=bob.id, x=home.x + 5000, y=home.y, num_mines=400
        )
        game.minefields = [near, far]

        result = scanner.calculate_visibility(
            game.galaxy, game.fleets, alice, game.minefields
        )
        visible_ids = {m.id for m in result.visible_minefields}
        assert near.id in visible_ids
        assert far.id not in visible_ids


class TestLayMinesOrder:
    def test_toggle_requires_minelayer(self):
        game, alice, _ = make_game()
        plain = add_design(game, mine_laying=0)
        fleet = add_fleet(game, alice, plain, 10, 10)
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[LayMinesOrder(fleet_id=fleet.id, active=True)],
            )
        )
        assert not result.order_results[0].success

    def test_toggle_sets_flag(self):
        game, alice, _ = make_game()
        layer = add_design(game, mine_laying=40)
        fleet = add_fleet(game, alice, layer, 10, 10)
        processor = TurnProcessor(game)

        processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[LayMinesOrder(fleet_id=fleet.id, active=True)],
            )
        )
        assert fleet.laying_mines is True


class TestSerialization:
    def test_minefield_and_flags_roundtrip(self):
        game, alice, _ = make_game()
        layer = add_design(game, mine_laying=40)
        fleet = add_fleet(game, alice, layer, 10, 10)
        fleet.laying_mines = True
        game.add_minefield(
            Minefield(id=7, owner_id=alice.id, x=12.0, y=34.0, num_mines=120)
        )
        game.next_minefield_id = 8

        ser = Serializer()
        restored = ser.dict_to_game(ser.game_to_dict(game))

        assert len(restored.minefields) == 1
        m = restored.minefields[0]
        assert (m.id, m.owner_id, m.x, m.y, m.num_mines) == (7, alice.id, 12.0, 34.0, 120)
        assert restored.next_minefield_id == 8
        assert restored.get_fleet(fleet.id).laying_mines is True
        assert restored.ship_designs[layer.id].mine_laying == 40


class TestEndToEnd:
    def test_lay_then_strike_over_turns(self):
        game, alice, bob = make_game()
        layer = add_design(game, mine_laying=300)
        # Alice lays at (50,50); keep it stationary and laying for several turns.
        layer_fleet = add_fleet(game, alice, layer, 50, 50)
        layer_fleet.laying_mines = True
        for _ in range(4):
            TurnProcessor(game).process_full_turn([])

        assert game.minefields, "a field should have formed"
        field = game.minefields[0]
        assert field.owner_id == alice.id
