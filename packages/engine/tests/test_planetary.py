"""M6 planetary warfare: defenses, invasion, terraforming, TT trait."""

from stars.engine import racewizard, rules, shipyard
from stars.engine.economy import (
    item_unit_cost,
    process_production,
    terraform_blocker,
    terraform_limit,
)
from stars.engine.game import create_new_game
from stars.engine.planetary import best_defense_type, defense_coverage
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.fleet import Fleet, Ship, Waypoint, WaypointTask
from stars.models.orders import InvadeOrder, PlayerOrders, SetProductionOrder
from stars.models.production import ProductionItem


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=3)
    return game, game.players[0], game.players[1]


def freighter(game):
    # Freighter with two Super Cargo Pods: 400 kT = 40,000 colonists
    return shipyard.compile_design(
        "Trooper", shipyard.HULLS[3], [1, 23, 23, None], design_id=99, owner_id=None
    )


def add_troop_fleet(game, player, planet, colonists):
    design = freighter(game)
    game.ship_designs[design.id] = design
    ship = Ship(
        id=game.allocate_ship_id(),
        design_id=design.id,
        fuel=design.fuel_capacity,
        cargo_colonists=colonists,
    )
    fleet = Fleet(
        id=game.allocate_fleet_id(),
        name="Troops",
        owner_id=player.id,
        x=planet.x,
        y=planet.y,
        ships=[ship],
    )
    game.add_fleet(fleet)
    return fleet


class TestDefenses:
    def test_defense_types_are_tech_gated(self):
        game, alice, bob = make_game()
        assert best_defense_type(alice)[0] == "SDI"
        alice.tech_levels["energy"] = 5
        assert best_defense_type(alice)[0] == "Missile Battery"
        alice.tech_levels["energy"] = 16
        assert best_defense_type(alice)[0] == "Planetary Shield"

    def test_coverage_compounds_and_caps(self):
        game, alice, bob = make_game()
        assert defense_coverage(alice, 0) == 0.0
        low = defense_coverage(alice, 10)
        high = defense_coverage(alice, 100)
        assert 0 < low < high < 1
        # Units beyond the cap add nothing
        assert defense_coverage(alice, 500) == high


class TestInvasion:
    def test_successful_invasion_captures_planet(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        target.starbase = None
        target.population = 10_000
        target.mines = 20
        target.factories = 20
        target.defenses = 0
        fleet = add_troop_fleet(game, alice, target, 30_000)
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[
                    InvadeOrder(
                        fleet_id=fleet.id, planet_id=target.id, colonists=30_000
                    )
                ],
            )
        )

        assert result.order_results[0].success
        assert target.owner_id == alice.id
        # 30k drop vs 10k * 1.1 defense strength = 19k settlers remain
        assert target.population == 30_000 - int(10_000 * rules.GROUND_DEFENSE_RATIO)
        # Partial installation survival, defenses razed
        assert target.mines == int(20 * rules.INVASION_INSTALLATION_SURVIVAL)
        assert target.defenses == 0
        assert fleet.get_total_cargo()["colonists"] == 0
        assert any(e.kind == "invasion" for e in game.events)

    def test_repelled_invasion_bleeds_the_garrison(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        target.starbase = None
        target.population = 50_000
        target.defenses = 0
        fleet = add_troop_fleet(game, alice, target, 11_000)
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[
                    InvadeOrder(
                        fleet_id=fleet.id, planet_id=target.id, colonists=11_000
                    )
                ],
            )
        )

        assert result.order_results[0].success  # the order ran; the drop died
        assert target.owner_id == bob.id
        assert target.population == 50_000 - int(11_000 / rules.GROUND_DEFENSE_RATIO)

    def test_defenses_thin_the_landing_force(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        target.starbase = None
        target.population = 10_000
        target.defenses = 100  # ~63% coverage; * 0.75 factor kills ~47%
        fleet = add_troop_fleet(game, alice, target, 15_000)
        processor = TurnProcessor(game)

        processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[
                    InvadeOrder(
                        fleet_id=fleet.id, planet_id=target.id, colonists=15_000
                    )
                ],
            )
        )

        # 15k drop shrinks below the 11k defense strength: invasion fails
        assert target.owner_id == bob.id

    def test_starbase_blocks_invasion(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)  # has the Stardock
        fleet = add_troop_fleet(game, alice, target, 30_000)
        processor = TurnProcessor(game)

        error = processor.validate_invade_order(
            InvadeOrder(fleet_id=fleet.id, planet_id=target.id, colonists=30_000),
            alice.id,
        )

        assert error is not None and "starbase" in error

    def test_non_enemy_cannot_invade(self):
        game, alice, bob = make_game()
        alice.relations[bob.id] = "neutral"
        target = game.galaxy.get_planet(bob.home_world_id)
        target.starbase = None
        fleet = add_troop_fleet(game, alice, target, 30_000)
        processor = TurnProcessor(game)

        error = processor.validate_invade_order(
            InvadeOrder(fleet_id=fleet.id, planet_id=target.id, colonists=30_000),
            alice.id,
        )

        assert error is not None and "not at war" in error

    def test_invade_waypoint_task(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        target.starbase = None
        target.population = 5_000
        target.defenses = 0
        source = game.galaxy.get_planet(alice.home_world_id)
        fleet = add_troop_fleet(game, alice, source, 30_000)
        fleet.waypoints = [
            Waypoint(
                target.x,
                target.y,
                warp_speed=5,  # warp 10 would drain the freighter's tanks
                task=WaypointTask(
                    kind="invade", planet_id=target.id, colonists=30_000
                ),
            )
        ]

        processor = TurnProcessor(game)
        for _ in range(10):
            processor.process_full_turn([])
            if target.owner_id == alice.id:
                break

        assert target.owner_id == alice.id


class TestTerraforming:
    def test_limit_gated_on_paired_tech(self):
        game, alice, bob = make_game()
        assert terraform_limit(alice, "gravity") == 0
        alice.tech_levels["biotechnology"] = 2
        assert terraform_limit(alice, "gravity") == 0  # propulsion still 0
        alice.tech_levels["propulsion"] = 1
        assert (
            terraform_limit(alice, "gravity") == rules.TERRAFORM_CLICKS_PER_TECH
        )

    def test_terraform_moves_env_toward_ideal(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        home.gravity = 40  # ideal is 50
        alice.tech_levels["biotechnology"] = 3
        alice.tech_levels["propulsion"] = 3
        home.production_queue = [
            ProductionItem(item_type="terraform_gravity", quantity=2)
        ]

        process_production(game, home, available=1000)

        assert home.gravity == 42
        assert home.original_gravity == 40
        assert any(e.kind == "terraformed" for e in game.events)

    def test_terraform_stops_at_tech_limit(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        home.gravity = 40
        alice.tech_levels["biotechnology"] = 1
        alice.tech_levels["propulsion"] = 1  # limit = 2 clicks
        home.production_queue = [
            ProductionItem(item_type="terraform_gravity", quantity=10)
        ]

        process_production(game, home, available=10_000)

        assert home.gravity == 42  # limit reached, rest skipped
        assert not home.production_queue
        assert any(e.kind == "production_skipped" for e in game.events)

    def test_terraform_requires_tech_at_validation(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        processor = TurnProcessor(game)

        error = processor.validate_production_order(
            SetProductionOrder(
                planet_id=home.id,
                items=[ProductionItem(item_type="terraform_radiation")],
            ),
            alice.id,
        )

        assert error is not None and "biotechnology" in error

    def test_ideal_planet_skips_terraform(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)  # env at ideals
        alice.tech_levels["biotechnology"] = 3
        alice.tech_levels["energy"] = 3
        blocker = terraform_blocker(game, home, "temperature")
        assert blocker is not None and "already ideal" in blocker

    def test_total_terraforming_lrt(self):
        game, alice, bob = make_game()
        alice.race.lrts.add("TT")
        # TT terraforms even at tech 0 and pays less per click
        assert terraform_limit(alice, "gravity") == rules.TERRAFORM_TT_BONUS
        home = game.galaxy.get_planet(alice.home_world_id)
        res, *_ = item_unit_cost(game, "terraform_gravity", None, home)
        assert res == int(
            rules.TERRAFORM_COST[0] * rules.TERRAFORM_TT_COST_FACTOR
        )

    def test_tt_is_priced_by_the_wizard(self):
        race = create_new_game(["X"], seed=1).players[0].race
        base_remaining, errors = racewizard.validate_race(race)
        assert not errors
        race.lrts.add("TT")
        remaining, errors = racewizard.validate_race(race)
        assert not errors
        assert remaining == base_remaining - racewizard.LRT_COSTS["TT"]


class TestSerialization:
    def test_bomb_and_terraform_fields_roundtrip(self):
        game, alice, bob = make_game()
        bomber = shipyard.compile_design(
            "Bomber", shipyard.HULLS[10], [1, 29, 30, None, None],
            design_id=game.allocate_design_id(), owner_id=alice.id,
        )
        game.ship_designs[bomber.id] = bomber
        home = game.galaxy.get_planet(alice.home_world_id)
        home.original_gravity = 33

        serializer = Serializer()
        data = serializer.game_to_dict(game)
        reloaded = serializer.dict_to_game(data)

        assert serializer.game_to_dict(reloaded) == data
        design = reloaded.ship_designs[bomber.id]
        assert design.bomb_kill_pct == bomber.bomb_kill_pct > 0
        assert design.bomb_smart_pct == bomber.bomb_smart_pct > 0
        assert reloaded.galaxy.get_planet(home.id).original_gravity == 33
