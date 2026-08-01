"""Tests for colonize/transfer tasks attached to fleet waypoints."""

from stars.engine import shipyard
from stars.engine.game import create_new_game
from stars.engine.habitability import habitability
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.fleet import Fleet, Ship, Waypoint, WaypointTask
from stars.models.orders import MoveOrder, PlayerOrders


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=1)
    alice = game.players[0]
    home = game.galaxy.get_planet(alice.home_world_id)
    return game, alice, home


def colony_design(game):
    for design in game.ship_designs.values():
        if design.is_colonizer:
            return design
    design = shipyard.compile_design(
        "Colony Ship",
        shipyard.HULLS[2],
        [1, 25, 23],
        design_id=game.allocate_design_id(),
    )
    game.ship_designs[design.id] = design
    return design


def add_colony_fleet(game, player, x, y, colonists=25_000):
    design = colony_design(game)
    ship = Ship(
        id=game.allocate_ship_id(),
        design_id=design.id,
        fuel=design.fuel_capacity,
        cargo_colonists=colonists,
    )
    fleet = Fleet(
        id=game.allocate_fleet_id(),
        name="Colony Fleet",
        owner_id=player.id,
        x=x,
        y=y,
        ships=[ship],
    )
    game.add_fleet(fleet)
    return fleet


def find_habitable_unowned(game, race):
    for planet in game.galaxy.planets:
        if planet.owner_id is None and habitability(race, planet) >= 1:
            return planet
    raise AssertionError("no habitable unowned planet in test galaxy")


class TestColonizeTask:
    def test_colonize_fires_on_arrival(self):
        game, alice, home = make_game()
        target = find_habitable_unowned(game, alice.race)
        # 4 LY out at warp 5 -> reaches the target in a single turn.
        fleet = add_colony_fleet(game, alice, target.x - 4, target.y)
        fleet.waypoints = [
            Waypoint(
                target.x,
                target.y,
                warp_speed=5,
                task=WaypointTask(kind="colonize", planet_id=target.id),
            )
        ]

        results = TurnProcessor(game).process_full_turn(
            [PlayerOrders(player_id=alice.id, turn=game.turn, orders=[])]
        )

        assert target.owner_id == alice.id
        # 25k colonists settled, then the growth phase grows them further.
        assert target.population >= 25_000
        assert game.get_fleet(fleet.id) is None  # single colony ship consumed
        events = [e for r in results for e in r.events]
        assert any(e.kind == "colonized" for e in events)

    def test_task_only_fires_at_its_own_waypoint(self):
        game, alice, home = make_game()
        target = find_habitable_unowned(game, alice.race)
        # Route: a plain stop 4 LY short, then the target carrying the task.
        # Warp 2 covers 4 LY/turn, so each leg takes a full turn.
        fleet = add_colony_fleet(game, alice, target.x - 8, target.y)
        fleet.waypoints = [
            Waypoint(target.x - 4, target.y, warp_speed=2),
            Waypoint(
                target.x,
                target.y,
                warp_speed=2,
                task=WaypointTask(kind="colonize", planet_id=target.id),
            ),
        ]

        # Turn 1: reaches the first (taskless) waypoint -> no colonization yet.
        TurnProcessor(game).process_full_turn([])
        assert target.owner_id is None
        assert game.get_fleet(fleet.id) is not None

        # Turn 2: reaches the target waypoint -> colonizes.
        TurnProcessor(game).process_full_turn([])
        assert target.owner_id == alice.id

    def test_failure_emits_event_and_spares_fleet(self):
        game, alice, home = make_game()
        bob = game.players[1]
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        # Strip the defending starbase: this test is about the colonize
        # failure path, not the orbital battle the starbase would win.
        bob_home.starbase = None
        fleet = add_colony_fleet(game, alice, bob_home.x - 4, bob_home.y)
        fleet.waypoints = [
            Waypoint(
                bob_home.x,
                bob_home.y,
                warp_speed=5,
                task=WaypointTask(kind="colonize", planet_id=bob_home.id),
            )
        ]

        results = TurnProcessor(game).process_full_turn(
            [PlayerOrders(player_id=alice.id, turn=game.turn, orders=[])]
        )

        assert bob_home.owner_id == bob.id  # untouched
        assert game.get_fleet(fleet.id) is not None  # fleet survives
        events = [e for r in results for e in r.events]
        assert any(e.kind == "waypoint_task_failed" for e in events)


class TestMoveOrderCarriesTasks:
    def test_colonize_task_survives_move_order(self):
        # The full client path: the task arrives inside a MoveOrder, not by
        # direct assignment to the fleet (regression: execute_move_order used
        # to rebuild waypoints without copying the task).
        game, alice, home = make_game()
        target = find_habitable_unowned(game, alice.race)
        fleet = add_colony_fleet(game, alice, target.x - 4, target.y)
        order = MoveOrder(
            fleet_id=fleet.id,
            waypoints=[
                Waypoint(
                    target.x,
                    target.y,
                    warp_speed=5,
                    task=WaypointTask(kind="colonize", planet_id=target.id),
                )
            ],
        )

        TurnProcessor(game).process_full_turn(
            [PlayerOrders(player_id=alice.id, turn=game.turn, orders=[order])]
        )

        assert target.owner_id == alice.id
        assert game.get_fleet(fleet.id) is None  # colony ship consumed

    def test_transfer_task_survives_move_order(self):
        game, alice, home = make_game()
        fleet = add_colony_fleet(game, alice, home.x - 4, home.y, colonists=0)
        order = MoveOrder(
            fleet_id=fleet.id,
            waypoints=[
                Waypoint(
                    home.x,
                    home.y,
                    warp_speed=5,
                    task=WaypointTask(
                        kind="transfer", planet_id=home.id, colonists=20_000
                    ),
                )
            ],
        )

        TurnProcessor(game).process_full_turn(
            [PlayerOrders(player_id=alice.id, turn=game.turn, orders=[order])]
        )

        assert fleet.get_total_cargo()["colonists"] == 20_000


class TestTransferTask:
    def test_load_colonists_on_arrival(self):
        game, alice, home = make_game()
        # Empty colony ship 4 LY from home, flying back to load colonists.
        fleet = add_colony_fleet(game, alice, home.x - 4, home.y, colonists=0)
        fleet.waypoints = [
            Waypoint(
                home.x,
                home.y,
                warp_speed=5,
                task=WaypointTask(kind="transfer", planet_id=home.id, colonists=20_000),
            )
        ]

        results = TurnProcessor(game).process_full_turn(
            [PlayerOrders(player_id=alice.id, turn=game.turn, orders=[])]
        )

        # 20k colonists were loaded into the colony ship on arrival. (Planet
        # population also grows this turn, so compare the fleet cargo only.)
        assert fleet.get_total_cargo()["colonists"] == 20_000
        events = [e for r in results for e in r.events]
        assert any(e.kind == "transfer" for e in events)


class TestWaypointTaskSerialization:
    def test_fleet_waypoint_task_roundtrips(self):
        game, alice, home = make_game()
        fleet = add_colony_fleet(game, alice, home.x, home.y)
        fleet.waypoints = [
            Waypoint(
                home.x + 10,
                home.y,
                warp_speed=7,
                task=WaypointTask(
                    kind="transfer",
                    planet_id=home.id,
                    ironium=-5,
                    colonists=3000,
                ),
            )
        ]
        ser = Serializer()
        restored = ser.dict_to_fleet(ser.fleet_to_dict(fleet))
        task = restored.waypoints[0].task
        assert task is not None
        assert task.kind == "transfer"
        assert task.planet_id == home.id
        assert task.ironium == -5
        assert task.colonists == 3000

    def test_move_order_task_roundtrips(self):
        ser = Serializer()
        order = MoveOrder(
            fleet_id=7,
            waypoints=[
                Waypoint(
                    1.0,
                    2.0,
                    warp_speed=6,
                    task=WaypointTask(kind="colonize", planet_id=42),
                )
            ],
        )
        restored = ser.dict_to_order(ser.order_to_dict(order))
        assert restored.waypoints[0].task.kind == "colonize"
        assert restored.waypoints[0].task.planet_id == 42

    def test_taskless_waypoint_omits_task_key(self):
        ser = Serializer()
        d = ser._waypoint_to_dict(Waypoint(1.0, 2.0, warp_speed=6))
        assert "task" not in d


class TestTaskStopsContinuation:
    def test_fleet_stops_at_task_waypoint_despite_time_left(self):
        # Route: task waypoint 4 LY out, then another 4 LY on — at warp 5
        # (25 LY/turn) both are reachable, but the task must halt the turn.
        game, alice, home = make_game()
        target = find_habitable_unowned(game, alice.race)
        fleet = add_colony_fleet(game, alice, target.x - 4, target.y)
        fleet.waypoints = [
            Waypoint(
                target.x,
                target.y,
                warp_speed=5,
                task=WaypointTask(kind="colonize", planet_id=target.id),
            ),
            Waypoint(target.x + 4, target.y, warp_speed=5),
        ]

        TurnProcessor(game).process_full_turn([])

        # The colonize fired at the task waypoint; the fleet never went past.
        assert target.owner_id == alice.id
