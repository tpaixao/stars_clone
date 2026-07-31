"""Tests for colonization and cargo transfer orders."""

from stars.engine import shipyard
from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.models.fleet import Fleet, Ship, Waypoint
from stars.models.orders import ColonizeOrder, PlayerOrders, TransferCargoOrder


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=1)
    alice = game.players[0]
    home = game.galaxy.get_planet(alice.home_world_id)
    return game, alice, home


def colony_design(game):
    """Register a compiled colony design (250 kT cargo) if not present."""
    for design in game.ship_designs.values():
        if design.is_colonizer:
            return design
    # Colony hull + Settler's Delight, Colonization Module, Super Cargo Pod
    design = shipyard.compile_design(
        "Colony Ship",
        shipyard.HULLS[2],
        [1, 25, 23],
        design_id=game.allocate_design_id(),
    )
    game.ship_designs[design.id] = design
    return design


def add_colony_fleet(game, player, x, y, colonists=25_000):
    """Add a fleet with a loaded colony ship at the given location."""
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
    from stars.engine.habitability import habitability

    for planet in game.galaxy.planets:
        if planet.owner_id is None and habitability(race, planet) >= 1:
            return planet
    raise AssertionError("no habitable unowned planet in test galaxy")


class TestColonize:
    def test_successful_colonization(self):
        game, alice, home = make_game()
        target = find_habitable_unowned(game, alice.race)
        fleet = add_colony_fleet(game, alice, target.x, target.y)
        processor = TurnProcessor(game)

        order = ColonizeOrder(fleet_id=fleet.id, planet_id=target.id)
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )

        assert result.order_results[0].success
        assert target.owner_id == alice.id
        assert target.population == 25_000
        # single-ship fleet consumed entirely
        assert game.get_fleet(fleet.id) is None
        assert any(e.kind == "colonized" for e in game.events)

    def test_cannot_colonize_owned_planet(self):
        game, alice, home = make_game()
        bob = game.players[1]
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        fleet = add_colony_fleet(game, alice, bob_home.x, bob_home.y)
        processor = TurnProcessor(game)

        order = ColonizeOrder(fleet_id=fleet.id, planet_id=bob_home.id)
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success

    def test_must_be_at_planet(self):
        game, alice, home = make_game()
        target = find_habitable_unowned(game, alice.race)
        fleet = add_colony_fleet(game, alice, target.x + 5, target.y)
        processor = TurnProcessor(game)

        order = ColonizeOrder(fleet_id=fleet.id, planet_id=target.id)
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success

    def test_needs_loaded_colony_ship(self):
        game, alice, home = make_game()
        target = find_habitable_unowned(game, alice.race)
        fleet = add_colony_fleet(game, alice, target.x, target.y, colonists=0)
        processor = TurnProcessor(game)

        order = ColonizeOrder(fleet_id=fleet.id, planet_id=target.id)
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success


class TestTransferCargo:
    def test_load_colonists(self):
        game, alice, home = make_game()
        fleet = add_colony_fleet(game, alice, home.x, home.y, colonists=0)
        processor = TurnProcessor(game)
        pop_before = home.population

        order = TransferCargoOrder(
            fleet_id=fleet.id, planet_id=home.id, colonists=25_000
        )
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )

        assert result.order_results[0].success
        assert home.population == pop_before - 25_000
        assert fleet.get_total_cargo()["colonists"] == 25_000

    def test_unload_minerals(self):
        game, alice, home = make_game()
        fleet = add_colony_fleet(game, alice, home.x, home.y, colonists=0)
        fleet.ships[0].cargo_ironium = 50
        processor = TurnProcessor(game)
        before = home.surface_ironium

        order = TransferCargoOrder(fleet_id=fleet.id, planet_id=home.id, ironium=-50)
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )

        assert result.order_results[0].success
        assert home.surface_ironium == before + 50
        assert fleet.ships[0].cargo_ironium == 0

    def test_capacity_enforced(self):
        game, alice, home = make_game()
        fleet = add_colony_fleet(game, alice, home.x, home.y, colonists=0)
        processor = TurnProcessor(game)

        # Colony ship holds 250 kT = 25,000 colonists; ask for more
        order = TransferCargoOrder(
            fleet_id=fleet.id, planet_id=home.id, colonists=30_000
        )
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success

    def test_cannot_take_more_than_planet_has(self):
        game, alice, home = make_game()
        fleet = add_colony_fleet(game, alice, home.x, home.y, colonists=0)
        home.surface_ironium = 10
        processor = TurnProcessor(game)

        order = TransferCargoOrder(fleet_id=fleet.id, planet_id=home.id, ironium=50)
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success

    def test_cannot_transfer_at_foreign_planet(self):
        game, alice, home = make_game()
        bob = game.players[1]
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        fleet = add_colony_fleet(game, alice, bob_home.x, bob_home.y, colonists=0)
        processor = TurnProcessor(game)

        order = TransferCargoOrder(fleet_id=fleet.id, planet_id=bob_home.id, ironium=5)
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success


class TestFullColonizationFlow:
    def test_build_load_fly_colonize(self):
        """End-to-end: research tech, build colony ship, load, fly, colonize."""
        from stars.models.orders import MoveOrder
        from stars.models.production import ProductionItem
        from stars.models.orders import SetProductionOrder

        game, alice, home = make_game()
        # Super Cargo Pod is the highest tech in the recipe (construction 3)
        alice.tech_levels["construction"] = 3
        design = colony_design(game)

        # Queue a colony ship
        processor = TurnProcessor(game)
        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[
                    SetProductionOrder(
                        planet_id=home.id,
                        items=[
                            ProductionItem(
                                item_type="ship",
                                design_id=design.id,
                                quantity=1,
                            )
                        ],
                    )
                ],
            )
        )
        assert result.order_results[0].success

        # Run turns until the ship appears
        colony_fleet = None
        for _ in range(5):
            TurnProcessor(game).process_full_turn([])
            for fleet in game.get_player_fleets(alice.id):
                ships = [
                    s
                    for s in fleet.ships
                    if game.ship_designs[s.design_id].is_colonizer
                ]
                if ships:
                    colony_fleet = fleet
                    break
            if colony_fleet:
                break
        assert colony_fleet is not None, "colony ship was never built"

        target = find_habitable_unowned(game, alice.race)

        # Load colonists and fly to target
        TurnProcessor(game).process_full_turn(
            [
                PlayerOrders(
                    player_id=alice.id,
                    turn=game.turn,
                    orders=[
                        TransferCargoOrder(
                            fleet_id=colony_fleet.id,
                            planet_id=home.id,
                            colonists=25_000,
                        ),
                        MoveOrder(
                            fleet_id=colony_fleet.id,
                            waypoints=[Waypoint(x=target.x, y=target.y, warp_speed=5)],
                        ),
                    ],
                )
            ]
        )

        # Keep flying until arrival
        for _ in range(30):
            if not colony_fleet.is_moving():
                break
            TurnProcessor(game).process_full_turn([])
        assert colony_fleet.distance_to(target.x, target.y) <= 0.1

        # Colonize
        results = TurnProcessor(game).process_full_turn(
            [
                PlayerOrders(
                    player_id=alice.id,
                    turn=game.turn,
                    orders=[
                        ColonizeOrder(
                            fleet_id=colony_fleet.id, planet_id=target.id
                        )
                    ],
                )
            ]
        )
        assert results[0].order_results[0].success
        assert target.owner_id == alice.id
        assert target.population > 0


class TestFleetTransfer:
    """Fuel/cargo transfers between co-located fleets."""

    def _two_fleets(self):
        game, alice, home = make_game()
        giver = add_colony_fleet(game, alice, home.x, home.y, colonists=10_000)
        receiver = add_colony_fleet(game, alice, home.x, home.y, colonists=0)
        giver.ships[0].cargo_ironium = 40
        return game, alice, giver, receiver

    def test_transfer_cargo_and_fuel(self):
        from stars.models.orders import TransferBetweenFleetsOrder

        game, alice, giver, receiver = self._two_fleets()
        receiver.ships[0].fuel = 0
        order = TransferBetweenFleetsOrder(
            fleet_id=giver.id,
            target_fleet_id=receiver.id,
            ironium=40,
            colonists=10_000,
            fuel=50,
        )
        processor = TurnProcessor(game)
        assert processor.validate_fleet_transfer_order(order, alice.id) is None
        processor._exec_fleet_transfer(order, alice.id)

        assert giver.get_total_cargo()["ironium"] == 0
        assert receiver.get_total_cargo()["ironium"] == 40
        assert receiver.get_total_cargo()["colonists"] == 10_000
        assert receiver.get_total_fuel() == 50

    def test_negative_amounts_pull_from_target(self):
        from stars.models.orders import TransferBetweenFleetsOrder

        game, alice, giver, receiver = self._two_fleets()
        order = TransferBetweenFleetsOrder(
            fleet_id=receiver.id, target_fleet_id=giver.id, ironium=-40
        )
        processor = TurnProcessor(game)
        assert processor.validate_fleet_transfer_order(order, alice.id) is None
        processor._exec_fleet_transfer(order, alice.id)
        assert receiver.get_total_cargo()["ironium"] == 40

    def test_rejects_separated_fleets_and_overdraw(self):
        from stars.models.orders import TransferBetweenFleetsOrder

        game, alice, giver, receiver = self._two_fleets()
        processor = TurnProcessor(game)

        too_much = TransferBetweenFleetsOrder(
            fleet_id=giver.id, target_fleet_id=receiver.id, ironium=41
        )
        assert "Not enough ironium" in processor.validate_fleet_transfer_order(
            too_much, alice.id
        )

        receiver.x += 5
        apart = TransferBetweenFleetsOrder(
            fleet_id=giver.id, target_fleet_id=receiver.id, ironium=1
        )
        assert "same location" in processor.validate_fleet_transfer_order(
            apart, alice.id
        )

    def test_rejects_enemy_fleet(self):
        from stars.models.orders import TransferBetweenFleetsOrder

        game, alice, giver, receiver = self._two_fleets()
        receiver.owner_id = game.players[1].id
        processor = TurnProcessor(game)
        order = TransferBetweenFleetsOrder(
            fleet_id=giver.id, target_fleet_id=receiver.id, ironium=1
        )
        assert "owned by player" in processor.validate_fleet_transfer_order(
            order, alice.id
        )


class TestFuelExhaustion:
    def test_fleet_strands_when_fuel_runs_out(self):
        game, alice, home = make_game()
        fleet = add_colony_fleet(game, alice, home.x, home.y)
        fleet.ships[0].fuel = 1  # nearly dry
        fleet.waypoints = [Waypoint(home.x + 40, home.y, warp_speed=9)]

        results = TurnProcessor(game).process_full_turn(
            [PlayerOrders(player_id=alice.id, turn=game.turn, orders=[])]
        )

        assert not fleet.is_moving()  # route abandoned
        assert fleet.distance_to(home.x + 40, home.y) > 0.1  # never arrived
        events = [e for r in results for e in r.events]
        assert any(e.kind == "fuel_exhausted" for e in events)
