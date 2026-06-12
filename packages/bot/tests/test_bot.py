"""Unit tests for the scripted bot on hand-built view dicts."""

from stars_bot.bot import compute_orders


def make_design(id, name, **kwargs):
    d = {
        "id": id,
        "name": name,
        "fuel_capacity": 100,
        "scanner_range": 50.0,
        "warp_efficiency": 1.0,
        "attack": 0,
        "hit_points": 20,
        "cargo_capacity": 0,
        "is_colonizer": False,
        "cost_resources": 20,
        "cost_ironium": 8,
        "cost_boranium": 4,
        "cost_germanium": 4,
        "tech_requirements": {},
        "available": True,
    }
    d.update(kwargs)
    return d


DESIGNS = [
    make_design(1, "Scout"),
    make_design(2, "Colony Ship", is_colonizer=True, cargo_capacity=250),
    make_design(4, "Frigate", attack=10, hit_points=80),
]


def make_planet(id, x=50, y=50, **kwargs):
    p = {
        "id": id,
        "name": f"Planet {id}",
        "x": x,
        "y": y,
        "gravity": 50,
        "temperature": 50,
        "radiation": 50,
        "ironium": 50,
        "boranium": 50,
        "germanium": 50,
        "owner_id": None,
        "population": 0,
        "mines": 0,
        "factories": 0,
        "defenses": 0,
        "surface_ironium": 0,
        "surface_boranium": 0,
        "surface_germanium": 0,
        "mined_ironium_total": 0,
        "mined_boranium_total": 0,
        "mined_germanium_total": 0,
        "production_queue": [],
        "hab": 100,
    }
    p.update(kwargs)
    return p


def make_fleet(id, design_id, x=50, y=50, colonists=0, owner_id=1):
    return {
        "id": id,
        "name": f"Fleet {id}",
        "owner_id": owner_id,
        "x": x,
        "y": y,
        "ships": [
            {
                "id": id * 100,
                "design_id": design_id,
                "fuel": 100,
                "cargo_ironium": 0,
                "cargo_boranium": 0,
                "cargo_germanium": 0,
                "cargo_colonists": colonists,
                "damage": 0,
            }
        ],
        "destination_x": None,
        "destination_y": None,
        "warp_speed": 0,
    }


def make_view(**kwargs):
    view = {
        "player_id": 1,
        "turn": 5,
        "game_status": "active",
        "winner_id": None,
        "galaxy": {"width": 100, "height": 100},
        "race": {
            "name": "Bots",
            "scanner_bonus": 0,
            "ideal_gravity": 50,
            "ideal_temperature": 50,
            "ideal_radiation": 50,
            "growth_rate": 0.1,
        },
        "home_world_id": 1,
        "tech_levels": {"weapons": 0, "propulsion": 0, "construction": 1, "electronics": 0},
        "research_field": "construction",
        "research_budget_pct": 15,
        "research_progress": {"weapons": 0, "propulsion": 0, "construction": 0, "electronics": 0},
        "ship_designs": DESIGNS,
        "my_planets": [],
        "my_fleets": [],
        "scanned_planets": [],
        "scanned_fleets": [],
        "known_planets": [],
        "events": [],
    }
    view.update(kwargs)
    return view


def orders_of_type(doc, order_type):
    return [o for o in doc["orders"] if o["type"] == order_type]


class TestColonization:
    def test_colonizes_when_at_target(self):
        target = make_planet(7, x=30, y=30, hab=80)
        view = make_view(
            my_fleets=[make_fleet(1, design_id=2, x=30, y=30, colonists=25_000)],
            scanned_planets=[target],
        )
        doc = compute_orders(view)
        colonize = orders_of_type(doc, "colonize")
        assert colonize == [{"type": "colonize", "fleet_id": 1, "planet_id": 7}]

    def test_flies_loaded_colony_ship_to_best_target(self):
        good = make_planet(7, x=30, y=30, hab=90)
        poor = make_planet(8, x=20, y=20, hab=40)
        view = make_view(
            my_fleets=[make_fleet(1, design_id=2, x=50, y=50, colonists=25_000)],
            scanned_planets=[poor],
            known_planets=[good],
        )
        doc = compute_orders(view)
        moves = orders_of_type(doc, "move")
        assert len(moves) == 1
        assert moves[0]["destination_x"] == 30
        assert moves[0]["destination_y"] == 30

    def test_loads_colonists_at_home(self):
        home = make_planet(1, x=50, y=50, owner_id=1, population=250_000)
        view = make_view(
            my_planets=[home],
            my_fleets=[make_fleet(1, design_id=2, x=50, y=50, colonists=0)],
        )
        doc = compute_orders(view)
        transfers = orders_of_type(doc, "transfer")
        assert len(transfers) == 1
        assert transfers[0]["colonists"] == 25_000

    def test_ignores_uninhabitable_targets(self):
        bad = make_planet(7, x=30, y=30, hab=0)
        view = make_view(
            my_fleets=[make_fleet(1, design_id=2, x=30, y=30, colonists=25_000)],
            scanned_planets=[bad],
        )
        doc = compute_orders(view)
        assert orders_of_type(doc, "colonize") == []


class TestProduction:
    def test_queues_mines_and_factories(self):
        home = make_planet(
            1, owner_id=1, population=100_000, mines=10, factories=10
        )
        view = make_view(my_planets=[home])
        doc = compute_orders(view)
        production = orders_of_type(doc, "production")
        assert len(production) == 1
        types = [i["item_type"] for i in production[0]["items"]]
        assert "mine" in types
        assert "factory" in types

    def test_skips_planets_with_queue(self):
        home = make_planet(
            1,
            owner_id=1,
            population=100_000,
            production_queue=[{"item_type": "mine", "quantity": 1, "design_id": None, "progress": 0, "minerals_paid": False}],
        )
        view = make_view(my_planets=[home])
        doc = compute_orders(view)
        assert orders_of_type(doc, "production") == []

    def test_builds_defenses_when_enemy_seen(self):
        home = make_planet(1, owner_id=1, population=100_000, mines=100, factories=40)
        enemy = make_fleet(99, design_id=4, x=60, y=60, owner_id=2)
        view = make_view(my_planets=[home], scanned_fleets=[enemy])
        doc = compute_orders(view)
        production = orders_of_type(doc, "production")[0]
        assert any(i["item_type"] == "defense" for i in production["items"])


class TestScouting:
    def test_idle_scout_gets_exploration_order(self):
        view = make_view(my_fleets=[make_fleet(1, design_id=1, x=50, y=50)])
        doc = compute_orders(view)
        moves = orders_of_type(doc, "move")
        assert len(moves) == 1
        assert moves[0]["fleet_id"] == 1

    def test_moving_scout_left_alone(self):
        fleet = make_fleet(1, design_id=1)
        fleet["destination_x"] = 10
        fleet["destination_y"] = 10
        fleet["warp_speed"] = 5
        view = make_view(my_fleets=[fleet])
        doc = compute_orders(view)
        assert orders_of_type(doc, "move") == []


class TestResearchAndThreat:
    def test_researches_weapons_once_colony_available(self):
        view = make_view()  # colony ship available in DESIGNS
        doc = compute_orders(view)
        research = orders_of_type(doc, "research")
        assert research and research[0]["field"] == "weapons"

    def test_armed_fleet_responds_to_threat(self):
        home = make_planet(1, owner_id=1, population=100_000)
        defender = make_fleet(2, design_id=4, x=90, y=90)
        enemy = make_fleet(99, design_id=4, x=55, y=55, owner_id=2)
        view = make_view(
            my_planets=[home], my_fleets=[defender], scanned_fleets=[enemy]
        )
        doc = compute_orders(view)
        moves = [o for o in orders_of_type(doc, "move") if o["fleet_id"] == 2]
        assert moves and moves[0]["destination_x"] == 50


class TestDeterminism:
    def test_same_view_same_orders(self):
        home = make_planet(1, owner_id=1, population=250_000)
        view = make_view(
            my_planets=[home],
            my_fleets=[
                make_fleet(1, design_id=1, x=50, y=50),
                make_fleet(2, design_id=2, x=50, y=50),
            ],
            scanned_planets=[make_planet(7, x=30, y=30, hab=70)],
        )
        assert compute_orders(view) == compute_orders(view)
