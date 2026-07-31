"""Tests for the ship designer: catalogs, compile_design, validate_design,
and the create/delete design orders."""

import pytest

from stars.engine import rules, shipyard
from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.models.fleet import Fleet, Ship
from stars.models.orders import (
    CreateDesignOrder,
    DeleteDesignOrder,
    PlayerOrders,
    SetProductionOrder,
)
from stars.models.production import ProductionItem


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=7)
    return game, game.players[0], game.players[1]


# Frigate hull: engine, weapon, weapon, defense, general
FRIGATE_FILLS = [2, 6, 7, 10, 13]  # Long Hump 6, X-Ray, Beta Torp, Tritanium, Mole-skin


class TestCompileDesign:
    def test_frigate_aggregates(self):
        design = shipyard.compile_design("Sabre", shipyard.HULLS[4], FRIGATE_FILLS)

        assert design.hull_id == 4
        assert design.slot_fills == FRIGATE_FILLS
        assert design.beam_attack == 10  # X-Ray Laser
        assert design.torpedo_attack == 15  # Beta Torpedo
        assert design.torpedo_accuracy == pytest.approx(0.65)
        assert design.armor == 40 + 15  # hull + Tritanium
        assert design.shields == 10  # Mole-skin
        assert design.fuel_capacity == 100 + 20  # hull + Long Hump bonus
        assert design.warp_efficiency == pytest.approx(0.85)
        assert design.scanner_range == 25.0  # hull base, no scanner fitted
        assert design.cargo_capacity == 0
        assert not design.is_colonizer
        # cost = hull 25/12/8/4 + engine 8/4/0/3 + xray 9/0/7/0
        #        + beta 18/2/13/0 + armor 5/5/0/0 + shield 4/0/0/3
        assert design.cost_resources == 25 + 8 + 9 + 18 + 5 + 4
        assert design.cost_ironium == 12 + 4 + 0 + 2 + 5 + 0
        assert design.cost_boranium == 8 + 0 + 7 + 13 + 0 + 0
        assert design.cost_germanium == 4 + 3 + 0 + 0 + 0 + 3
        # merged tech requirements: hull weap 2, engine prop 1, beta weap 4,
        # shield elec 1
        assert design.tech_requirements == {
            "weapons": 4,
            "propulsion": 1,
            "electronics": 1,
        }
        # legacy derived sums
        assert design.attack == 25
        assert design.hit_points == 65

    def test_best_scanner_wins(self):
        # Scout hull: engine, electronics, general; Rhino 60 + Bat 30 in general
        design = shipyard.compile_design("Eyes", shipyard.HULLS[1], [1, 17, 16])
        assert design.scanner_range == 60.0

    def test_best_engine_efficiency_wins(self):
        # Cruiser has two engine slots
        fills = [2, 4, None, None, None, None, None, None, None, None, None]
        design = shipyard.compile_design("Twin", shipyard.HULLS[6], fills)
        assert design.warp_efficiency == pytest.approx(0.50)
        assert design.fuel_capacity == 250 + 20 + 80

    def test_colonization_module_makes_colonizer(self):
        design = shipyard.compile_design("Santa Maria", shipyard.HULLS[2], [1, 25, 22])
        assert design.is_colonizer
        assert design.cargo_capacity == 50 + 70

    def test_computer_and_jammer_aggregates(self):
        # Destroyer electronics slot
        fills = [1, 7, None, None, None, None, 18]
        design = shipyard.compile_design("Marksman", shipyard.HULLS[5], fills)
        assert design.computer_bonus == pytest.approx(0.15)
        assert design.jammer_penalty == 0.0

    def test_starter_design(self):
        starter = shipyard.starter_design(design_id=1)
        assert starter.name == "Pathfinder"
        assert starter.owner_id is None
        assert starter.hull_id == 1
        assert starter.is_colonizer is False
        assert starter.fuel_capacity == 50 + 60  # hull + Fuel Tank
        assert starter.scanner_range == 30.0  # Bat Scanner
        assert starter.attack == 0


class TestValidateDesign:
    def validate(self, player, name, hull_id, fills, designs=None):
        return shipyard.validate_design(player, name, hull_id, fills, designs or {})

    def test_valid_design(self):
        game, alice, bob = make_game()
        alice.tech_levels.update({"weapons": 4, "propulsion": 1, "electronics": 1})
        assert self.validate(alice, "Sabre", 4, FRIGATE_FILLS) == []

    def test_hull_tech_required(self):
        game, alice, bob = make_game()
        errors = self.validate(alice, "Sabre", 4, [1, None, None, None, None])
        assert any("Frigate hull" in e for e in errors)

    def test_component_tech_required(self):
        game, alice, bob = make_game()
        alice.tech_levels["weapons"] = 2
        errors = self.validate(alice, "Sabre", 4, [1, 7, None, None, None])
        assert any("Beta Torpedo" in e for e in errors)

    def test_engine_slot_must_be_filled(self):
        game, alice, bob = make_game()
        errors = self.validate(alice, "Drifter", 1, [None, None, None])
        assert any("Engine slot" in e for e in errors)

    def test_slot_type_enforced(self):
        game, alice, bob = make_game()
        # Laser (weapon) in the Scout's electronics slot
        errors = self.validate(alice, "Wrong", 1, [1, 5, None])
        assert any("does not fit" in e for e in errors)

    def test_engine_rejected_in_general_slot(self):
        game, alice, bob = make_game()
        # Engine in the Scout's general slot
        errors = self.validate(alice, "TwoEngines", 1, [1, None, 1])
        assert any("does not fit" in e for e in errors)

    def test_general_slot_accepts_non_engine(self):
        game, alice, bob = make_game()
        # Tritanium Armor (defense component) in the Scout's general slot
        assert self.validate(alice, "Tank Scout", 1, [1, None, 10]) == []

    def test_wrong_slot_count(self):
        game, alice, bob = make_game()
        errors = self.validate(alice, "Short", 1, [1])
        assert any("slots" in e for e in errors)

    def test_unknown_hull_and_component(self):
        game, alice, bob = make_game()
        assert any("Unknown hull" in e for e in self.validate(alice, "X", 99, []))
        errors = self.validate(alice, "X", 1, [1, 999, None])
        assert any("Unknown component" in e for e in errors)

    def test_colony_hull_requires_module(self):
        game, alice, bob = make_game()
        alice.tech_levels["construction"] = 1
        errors = self.validate(alice, "Hollow", 2, [1, 24, None])
        assert any("Colonization Module" in e for e in errors)
        assert self.validate(alice, "Settler", 2, [1, 25, None]) == []

    def test_empty_name_rejected(self):
        game, alice, bob = make_game()
        errors = self.validate(alice, "   ", 1, [1, None, None])
        assert any("name" in e for e in errors)

    def test_design_cap(self):
        game, alice, bob = make_game()
        designs = {}
        for i in range(rules.DESIGN_CAP):
            design = shipyard.compile_design(
                f"D{i}", shipyard.HULLS[1], [1, None, None],
                design_id=i + 10, owner_id=alice.id,
            )
            designs[design.id] = design
        errors = self.validate(alice, "One Too Many", 1, [1, None, None], designs)
        assert any("cap" in e for e in errors)
        # Bob is unaffected by Alice's designs
        assert self.validate(bob, "Bob's Scout", 1, [1, None, None], designs) == []


class TestDesignOrders:
    def test_create_design_order(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)
        order = CreateDesignOrder(name="Wasp", hull_id=1, slot_fills=[1, 16, None])

        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )

        assert result.order_results[0].success
        created = next(
            d for d in game.ship_designs.values() if d.name == "Wasp"
        )
        assert created.owner_id == alice.id
        assert created.hull_id == 1
        assert any(e.kind == "design_created" for e in game.events)

    def test_create_design_validates(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)
        order = CreateDesignOrder(name="Bad", hull_id=4, slot_fills=[1, 5, 5, 10, None])

        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )

        # Frigate hull needs weapons 2
        assert not result.order_results[0].success

    def test_created_design_buildable_in_production(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        processor = TurnProcessor(game)
        create = CreateDesignOrder(name="Wasp", hull_id=1, slot_fills=[1, 16, None])
        processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[create])
        )
        design = next(d for d in game.ship_designs.values() if d.name == "Wasp")

        produce = SetProductionOrder(
            planet_id=home.id,
            items=[ProductionItem(item_type="ship", design_id=design.id, quantity=1)],
        )
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[produce])
        )
        assert result.order_results[0].success

    def test_other_player_cannot_build_my_design(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)
        create = CreateDesignOrder(name="Secret", hull_id=1, slot_fills=[1, 16, None])
        processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[create])
        )
        design = next(d for d in game.ship_designs.values() if d.name == "Secret")

        bob_home = game.galaxy.get_planet(bob.home_world_id)
        produce = SetProductionOrder(
            planet_id=bob_home.id,
            items=[ProductionItem(item_type="ship", design_id=design.id, quantity=1)],
        )
        result = processor.process_orders(
            PlayerOrders(player_id=bob.id, turn=1, orders=[produce])
        )
        assert not result.order_results[0].success

    def test_delete_design_order(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)
        create = CreateDesignOrder(name="Ephemeral", hull_id=1, slot_fills=[1, None, None])
        processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[create])
        )
        design = next(d for d in game.ship_designs.values() if d.name == "Ephemeral")

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=1,
                orders=[DeleteDesignOrder(design_id=design.id)],
            )
        )
        assert result.order_results[0].success
        assert design.id not in game.ship_designs

    def test_cannot_delete_design_in_use(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)
        create = CreateDesignOrder(name="InUse", hull_id=1, slot_fills=[1, None, None])
        processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[create])
        )
        design = next(d for d in game.ship_designs.values() if d.name == "InUse")
        game.add_fleet(
            Fleet(
                id=game.allocate_fleet_id(),
                name="User",
                owner_id=alice.id,
                x=10,
                y=10,
                ships=[Ship(id=game.allocate_ship_id(), design_id=design.id)],
            )
        )

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=1,
                orders=[DeleteDesignOrder(design_id=design.id)],
            )
        )
        assert not result.order_results[0].success
        assert design.id in game.ship_designs

    def test_cannot_delete_queued_design(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        processor = TurnProcessor(game)
        create = CreateDesignOrder(name="Queued", hull_id=1, slot_fills=[1, None, None])
        processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[create])
        )
        design = next(d for d in game.ship_designs.values() if d.name == "Queued")
        home.production_queue = [
            ProductionItem(item_type="ship", design_id=design.id, quantity=1)
        ]

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=1,
                orders=[DeleteDesignOrder(design_id=design.id)],
            )
        )
        assert not result.order_results[0].success

    def test_cannot_delete_shared_starter(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)
        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id, turn=1, orders=[DeleteDesignOrder(design_id=1)]
            )
        )
        assert not result.order_results[0].success

    def test_cannot_delete_other_players_design(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)
        create = CreateDesignOrder(name="Mine", hull_id=1, slot_fills=[1, None, None])
        processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[create])
        )
        design = next(d for d in game.ship_designs.values() if d.name == "Mine")

        result = processor.process_orders(
            PlayerOrders(
                player_id=bob.id,
                turn=1,
                orders=[DeleteDesignOrder(design_id=design.id)],
            )
        )
        assert not result.order_results[0].success


class TestPhysicalStats:
    def test_compile_design_aggregates_mass_and_fuel_curve(self):
        from stars.engine import shipyard

        # Pathfinder: Scout hull (8) + Settler's Delight (2) + Bat Scanner (2)
        # + Fuel Tank (3)
        design = shipyard.starter_design(1)
        assert design.mass == 15
        assert design.fuel_usage == (10, 25, 45, 70, 100, 140, 200, 280, 380, 500)

    def test_physical_stats_backfills_unknown_hull(self):
        from stars.engine import shipyard

        mass, fuel_usage = shipyard.physical_stats(None, [])
        assert mass == 30
        assert fuel_usage == ()
