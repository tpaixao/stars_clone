"""Starbases: dock-gated production, orbital combat, repair."""

from stars.engine import shipyard
from stars.engine.combat import process_combat
from stars.engine.planetary import process_bombing
from stars.engine.economy import dock_allows, item_unit_cost
from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.fleet import Fleet, Ship
from stars.models.orders import PlayerOrders, SetProductionOrder
from stars.models.production import ProductionItem


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=1)
    alice = game.players[0]
    home = game.galaxy.get_planet(alice.home_world_id)
    return game, alice, home


def register(game, name, hull_id, fills, owner_id=None):
    design = shipyard.compile_design(
        name, shipyard.HULLS[hull_id], fills,
        design_id=game.allocate_design_id(), owner_id=owner_id,
    )
    game.ship_designs[design.id] = design
    return design


def add_fleet(game, player, design, x, y):
    fleet = Fleet(
        id=game.allocate_fleet_id(), name=f"{design.name} fleet",
        owner_id=player.id, x=x, y=y,
        ships=[Ship(id=game.allocate_ship_id(), design_id=design.id)],
    )
    game.add_fleet(fleet)
    return fleet


class TestStarterStarbase:
    def test_homeworlds_start_with_a_stardock(self):
        game, alice, home = make_game()
        assert home.starbase is not None
        design = game.ship_designs[home.starbase.design_id]
        assert design.name == shipyard.STARBASE_STARTER_NAME
        assert shipyard.is_starbase_design(design)
        assert shipyard.dock_capacity_of(design) > 0

    def test_starter_starbase_roundtrips(self):
        game, alice, home = make_game()
        ser = Serializer()
        restored = ser.dict_to_game(ser.game_to_dict(game))
        restored_home = restored.galaxy.get_planet(alice.home_world_id)
        assert restored_home.starbase == home.starbase


class TestDockGating:
    def test_ship_production_requires_dock(self):
        game, alice, home = make_game()
        target = next(p for p in game.galaxy.planets if p.owner_id is None)
        target.owner_id = alice.id
        target.population = 50_000

        processor = TurnProcessor(game)
        order = SetProductionOrder(
            planet_id=target.id,
            items=[ProductionItem(item_type="ship", design_id=1)],
        )
        error = processor.validate_production_order(order, alice.id)
        assert error is not None and "starbase dock" in error

        # The homeworld's starter dock accepts the same order
        home_order = SetProductionOrder(
            planet_id=home.id,
            items=[ProductionItem(item_type="ship", design_id=1)],
        )
        assert processor.validate_production_order(home_order, alice.id) is None

    def test_starbase_queued_before_ship_satisfies_dock(self):
        game, alice, home = make_game()
        alice.tech_levels["construction"] = 2  # Space Dock tech
        target = next(p for p in game.galaxy.planets if p.owner_id is None)
        target.owner_id = alice.id
        target.population = 50_000

        processor = TurnProcessor(game)
        order = SetProductionOrder(
            planet_id=target.id,
            items=[
                ProductionItem(item_type="starbase", design_id=2),
                ProductionItem(item_type="ship", design_id=1),
            ],
        )
        assert processor.validate_production_order(order, alice.id) is None

    def test_orbital_fort_cannot_build_ships(self):
        game, alice, home = make_game()
        fort = register(game, "Fort", 7, [5, 5, 10, 10])
        home.starbase = Ship(id=game.allocate_ship_id(), design_id=fort.id)
        scout = game.ship_designs[1]
        assert not dock_allows(game, home, scout)

    def test_starbase_design_rejected_as_ship_item(self):
        game, alice, home = make_game()
        processor = TurnProcessor(game)
        order = SetProductionOrder(
            planet_id=home.id,
            items=[ProductionItem(item_type="ship", design_id=2)],
        )
        error = processor.validate_production_order(order, alice.id)
        assert error is not None and "starbase design" in error


class TestStarbaseBuildAndUpgrade:
    def test_build_starbase_via_production(self):
        game, alice, home = make_game()
        alice.tech_levels["construction"] = 2
        target = next(p for p in game.galaxy.planets if p.owner_id is None)
        target.owner_id = alice.id
        target.population = 100_000
        target.surface_ironium = 200
        target.surface_boranium = 200
        target.surface_germanium = 200
        target.production_queue = [
            ProductionItem(item_type="starbase", design_id=2)
        ]

        for _ in range(10):
            TurnProcessor(game).process_full_turn(
                [PlayerOrders(player_id=alice.id, turn=game.turn, orders=[])]
            )
            if target.starbase is not None:
                break
        assert target.starbase is not None
        assert target.starbase.design_id == 2

    def test_upgrade_costs_the_delta(self):
        game, alice, home = make_game()
        station = register(game, "Big Station", 9,
                           [5, 5, 5, 5, 10, 10, 10, 16, 16, None])
        full = item_unit_cost(game, "starbase", station.id, planet=None)
        upgrade = item_unit_cost(game, "starbase", station.id, planet=home)
        assert upgrade[0] < full[0]  # resources: delta over the Stardock
        stardock = game.ship_designs[home.starbase.design_id]
        assert upgrade[0] >= max(1, int(full[0] * 0.1))
        assert upgrade[1] == max(full[1] - stardock.cost_ironium, 0)


class TestStarbaseCombat:
    def test_starbase_defends_its_planet(self):
        game, alice, bob = make_game()
        bob_player = game.players[1]
        bob_home = game.galaxy.get_planet(bob_player.home_world_id)
        # A lone unarmed scout attacks a planet with an armed Stardock
        scout = game.ship_designs[1]
        fleet = add_fleet(game, alice, scout, bob_home.x, bob_home.y)

        process_combat(game)

        assert game.get_fleet(fleet.id) is None  # scout destroyed
        assert bob_home.starbase is not None  # dock survives

    def test_destroyed_starbase_is_removed_then_bombardment_proceeds(self):
        game, alice, bob = make_game()
        bob_player = game.players[1]
        bob_home = game.galaxy.get_planet(bob_player.home_world_id)
        # Overwhelming force: several heavy cruisers
        cruiser = register(
            game, "Heavy", 6, [4, 4, 9, 9, 9, 9, 12, 12, 12, 18, None],
            owner_id=alice.id,
        )
        for _ in range(4):
            add_fleet(game, alice, cruiser, bob_home.x, bob_home.y)

        process_combat(game)
        assert bob_home.starbase is None

        # With the starbase down, a bomber can start killing colonists
        bomber = register(
            game, "Bomber", 10, [1, 29, 29, None, None], owner_id=alice.id
        )
        add_fleet(game, alice, bomber, bob_home.x, bob_home.y)
        pop_before = bob_home.population
        process_bombing(game)
        assert bob_home.population < pop_before

    def test_starbase_blocks_bombing(self):
        game, alice, bob = make_game()
        bob_player = game.players[1]
        bob_home = game.galaxy.get_planet(bob_player.home_world_id)
        bomber = register(
            game, "Bomber", 10, [1, 29, 29, None, None], owner_id=alice.id
        )
        add_fleet(game, alice, bomber, bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombing(game)

        assert bob_home.population == pop_before


class TestRepair:
    def test_repair_rates_scale_with_location(self):
        game, alice, home = make_game()
        frigate = register(game, "Frig", 4, [1, 5, 5, 10, None], owner_id=alice.id)
        at_dock = add_fleet(game, alice, frigate, home.x, home.y)
        in_space = add_fleet(game, alice, frigate, home.x + 30, home.y)
        at_dock.ships[0].damage = 30
        in_space.ships[0].damage = 30

        TurnProcessor(game).process_repair()

        dock_healed = 30 - at_dock.ships[0].damage
        space_healed = 30 - in_space.ships[0].damage
        assert dock_healed > space_healed > 0

    def test_moving_fleets_do_not_repair(self):
        from stars.models.fleet import Waypoint

        game, alice, home = make_game()
        frigate = register(game, "Frig", 4, [1, 5, 5, 10, None], owner_id=alice.id)
        fleet = add_fleet(game, alice, frigate, home.x + 30, home.y)
        fleet.ships[0].damage = 30
        fleet.waypoints = [Waypoint(home.x, home.y, warp_speed=5)]

        TurnProcessor(game).process_repair()

        assert fleet.ships[0].damage == 30

    def test_starbase_repairs_itself(self):
        game, alice, home = make_game()
        home.starbase.damage = 50

        TurnProcessor(game).process_repair()

        assert home.starbase.damage < 50
