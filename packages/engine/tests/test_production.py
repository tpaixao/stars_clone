"""Tests for production queues and research."""

from stars.engine import shipyard
from stars.engine.economy import process_production
from stars.engine.game import create_new_game
from stars.engine.research import apply_research, cost_for_level
from stars.engine.turn import TurnProcessor
from stars.models.orders import PlayerOrders, SetProductionOrder, SetResearchOrder
from stars.models.production import ProductionItem


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=1)
    alice = game.players[0]
    home = game.galaxy.get_planet(alice.home_world_id)
    return game, alice, home


class TestProductionQueue:
    def test_build_mine(self):
        game, alice, home = make_game()
        home.production_queue = [ProductionItem(item_type="mine", quantity=2)]
        before = home.mines
        process_production(game, home, available=10)  # 2 mines at 5 resources each
        assert home.mines == before + 2
        assert home.production_queue == []

    def test_partial_progress_carries_over(self):
        game, alice, home = make_game()
        home.production_queue = [ProductionItem(item_type="factory", quantity=1)]
        process_production(game, home, available=6)  # factory costs 10
        assert home.factories == 10  # unchanged (homeworld starts with 10)
        item = home.production_queue[0]
        assert item.progress == 6
        assert item.minerals_paid
        process_production(game, home, available=4)
        assert home.factories == 11
        assert home.production_queue == []

    def test_minerals_deducted_up_front(self):
        game, alice, home = make_game()
        home.surface_germanium = 4
        home.production_queue = [ProductionItem(item_type="factory", quantity=1)]
        process_production(game, home, available=1)
        assert home.surface_germanium == 0  # factory costs 4 germanium

    def test_queue_stalls_without_minerals(self):
        game, alice, home = make_game()
        home.surface_germanium = 3  # factory needs 4
        home.production_queue = [ProductionItem(item_type="factory", quantity=1)]
        process_production(game, home, available=100)
        assert home.production_queue[0].progress == 0
        assert not home.production_queue[0].minerals_paid
        assert any(e.kind == "production_stalled" for e in game.events)

    def test_ship_built_spawns_fleet(self):
        game, alice, home = make_game()
        starter = game.ship_designs[1]  # shared Pathfinder
        fleet_count = len(game.fleets)
        home.production_queue = [
            ProductionItem(item_type="ship", design_id=starter.id, quantity=1)
        ]
        process_production(game, home, available=starter.cost_resources)
        assert len(game.fleets) == fleet_count + 1
        new_fleet = game.fleets[-1]
        assert new_fleet.owner_id == alice.id
        assert new_fleet.x == home.x and new_fleet.y == home.y
        assert any(e.kind == "ship_built" for e in game.events)

    def test_leftover_resources_discarded(self):
        game, alice, home = make_game()
        home.production_queue = [ProductionItem(item_type="mine", quantity=1)]
        process_production(game, home, available=100)
        assert home.production_queue == []  # no crash, surplus simply lost


class TestProductionOrders:
    def test_set_production_order(self):
        game, alice, home = make_game()
        processor = TurnProcessor(game)
        order = SetProductionOrder(
            planet_id=home.id,
            items=[ProductionItem(item_type="mine", quantity=3)],
        )
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert result.order_results[0].success
        assert len(home.production_queue) == 1

    def test_cannot_set_other_players_production(self):
        game, alice, home = make_game()
        bob = game.players[1]
        processor = TurnProcessor(game)
        order = SetProductionOrder(
            planet_id=home.id,
            items=[ProductionItem(item_type="mine", quantity=1)],
        )
        result = processor.process_orders(
            PlayerOrders(player_id=bob.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success

    def test_ship_requires_tech(self):
        game, alice, home = make_game()
        # A cruiser design Alice owns but lacks the tech to build
        cruiser = shipyard.compile_design(
            "Big Stick",
            shipyard.HULLS[6],
            [1, 1, 5, 5, 5, 5, 10, 10, 10, None, None],
            design_id=game.allocate_design_id(),
            owner_id=alice.id,
        )
        game.ship_designs[cruiser.id] = cruiser
        processor = TurnProcessor(game)
        order = SetProductionOrder(
            planet_id=home.id,
            items=[ProductionItem(item_type="ship", design_id=cruiser.id, quantity=1)],
        )
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success
        assert "Cannot build" in result.order_results[0].message

    def test_ship_requires_ownership(self):
        game, alice, home = make_game()
        bob = game.players[1]
        # A design Bob owns; Alice has the tech but not the blueprints
        frigate = shipyard.compile_design(
            "Bob's Frigate",
            shipyard.HULLS[4],
            [1, 5, 5, 10, None],
            design_id=game.allocate_design_id(),
            owner_id=bob.id,
        )
        game.ship_designs[frigate.id] = frigate
        alice.tech_levels["weapons"] = 2
        processor = TurnProcessor(game)
        order = SetProductionOrder(
            planet_id=home.id,
            items=[ProductionItem(item_type="ship", design_id=frigate.id, quantity=1)],
        )
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert not result.order_results[0].success


class TestResearch:
    def test_level_costs_escalate(self):
        assert cost_for_level(0) == 50
        assert cost_for_level(1) == 88  # 50 * 1.75
        assert cost_for_level(2) > cost_for_level(1)

    def test_apply_research_advances_level(self):
        game, alice, home = make_game()
        alice.research_field = "construction"
        event = apply_research(alice, budget=50, turn=1)
        assert alice.tech_levels["construction"] == 1
        assert event is not None and event.kind == "research"

    def test_progress_accumulates(self):
        game, alice, home = make_game()
        alice.research_field = "weapons"
        apply_research(alice, budget=30, turn=1)
        assert alice.tech_levels["weapons"] == 0
        apply_research(alice, budget=25, turn=2)
        assert alice.tech_levels["weapons"] == 1
        assert alice.research_progress["weapons"] == 5

    def test_research_order(self):
        game, alice, home = make_game()
        processor = TurnProcessor(game)
        order = SetResearchOrder(field="weapons", budget_pct=30)
        result = processor.process_orders(
            PlayerOrders(player_id=alice.id, turn=1, orders=[order])
        )
        assert result.order_results[0].success
        assert alice.research_field == "weapons"
        assert alice.research_budget_pct == 30

    def test_all_six_fields_researchable(self):
        game, alice, home = make_game()
        assert set(alice.tech_levels) == {
            "energy",
            "weapons",
            "propulsion",
            "construction",
            "electronics",
            "biotechnology",
        }
        processor = TurnProcessor(game)
        for field in ("energy", "biotechnology"):
            order = SetResearchOrder(field=field, budget_pct=30)
            result = processor.process_orders(
                PlayerOrders(player_id=alice.id, turn=1, orders=[order])
            )
            assert result.order_results[0].success
            apply_research(alice, budget=50, turn=1)
            assert alice.tech_levels[field] == 1

    def test_research_funded_by_turn_processing(self):
        game, alice, home = make_game()
        processor = TurnProcessor(game)
        # Homeworld: 250k pop + 10 factories = 260 resources; 15% -> 39/turn
        processor.process_full_turn([])
        assert alice.research_progress["construction"] == 39
        processor.process_full_turn([])
        assert alice.tech_levels["construction"] == 1
