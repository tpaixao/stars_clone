"""Unit tests for the scripted bot on hand-built view dicts."""

from stars_bot.bot import compute_orders


def make_design(id, name, **kwargs):
    d = {
        "id": id,
        "name": name,
        "owner_id": None,
        "hull_id": None,
        "slot_fills": [],
        "fuel_capacity": 100,
        "scanner_range": 50.0,
        "warp_efficiency": 1.0,
        "beam_attack": 0,
        "torpedo_attack": 0,
        "torpedo_accuracy": 0.0,
        "computer_bonus": 0.0,
        "jammer_penalty": 0.0,
        "armor": 20,
        "shields": 0,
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
    make_design(4, "Frigate", beam_attack=10, armor=80),
]


def make_hull(id, name, slots, available=True, **kwargs):
    h = {
        "id": id,
        "name": name,
        "base_armor": 10,
        "base_fuel": 100,
        "base_scanner": 25.0,
        "slots": slots,
        "cost_resources": 10,
        "cost_ironium": 5,
        "cost_boranium": 2,
        "cost_germanium": 2,
        "tech_requirements": {},
        "requires_colonization_module": False,
        "available": available,
    }
    h.update(kwargs)
    return h


def make_component(id, name, slot, available=True, **kwargs):
    c = {
        "id": id,
        "name": name,
        "slot": slot,
        "cost_resources": 5,
        "cost_ironium": 2,
        "cost_boranium": 0,
        "cost_germanium": 1,
        "tech_requirements": {},
        "warp_efficiency": 0.0,
        "fuel_bonus": 0,
        "kind": "",
        "attack": 0,
        "accuracy": 0.0,
        "armor": 0,
        "shield": 0,
        "scanner_range": 0.0,
        "computer_bonus": 0.0,
        "jammer_penalty": 0.0,
        "cargo": 0,
        "is_colonizer": False,
        "available": available,
    }
    c.update(kwargs)
    return c


HULLS = [
    make_hull(1, "Scout", ["engine", "electronics", "general"]),
    make_hull(
        2,
        "Colony",
        ["engine", "mechanical", "general"],
        requires_colonization_module=True,
    ),
    make_hull(4, "Frigate", ["engine", "weapon", "weapon", "defense", "general"]),
    make_hull(
        6,
        "Cruiser",
        [
            "engine", "engine",
            "weapon", "weapon", "weapon", "weapon",
            "defense", "defense", "defense",
            "electronics", "general",
        ],
        available=False,
    ),
]

COMPONENTS = [
    make_component(1, "Engine", "engine", warp_efficiency=1.0),
    make_component(5, "Laser", "weapon", kind="beam", attack=5),
    make_component(6, "X-Ray Laser", "weapon", kind="beam", attack=10),
    make_component(8, "Delta Torpedo", "weapon", kind="torpedo", attack=30, accuracy=0.75),
    make_component(10, "Tritanium Armor", "defense", armor=15),
    make_component(16, "Bat Scanner", "electronics", scanner_range=30.0),
    make_component(18, "Battle Computer", "electronics", computer_bonus=0.15),
    make_component(20, "Jammer 20", "electronics", jammer_penalty=0.15),
    make_component(22, "Cargo Pod", "mechanical", cargo=70),
    make_component(25, "Colonization Module", "mechanical", cargo=50, is_colonizer=True),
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
        "hulls": [],
        "components": [],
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
        # Flies to the best target with a colonize-on-arrival task.
        wp = moves[0]["waypoints"][0]
        assert wp["x"] == 30
        assert wp["y"] == 30
        assert wp["task"] == {"kind": "colonize", "planet_id": 7}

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


class TestTemplateDesigner:
    def test_creates_colonizer_when_module_unlocks(self):
        view = make_view(
            ship_designs=[make_design(1, "Scout")],  # no colonizer exists
            hulls=HULLS,
            components=COMPONENTS,
        )
        doc = compute_orders(view)
        creates = orders_of_type(doc, "create_design")
        colonizers = [
            c for c in creates if 25 in c["slot_fills"]
        ]
        assert len(colonizers) == 1
        assert colonizers[0]["hull_id"] == 2  # Colony hull

    def test_no_colonizer_churn_when_equal_design_exists(self):
        # Existing colonizer already matches the best recipe (50+70 kT)
        view = make_view(
            ship_designs=[
                make_design(1, "Scout"),
                make_design(2, "Colonizer", owner_id=1, is_colonizer=True, cargo_capacity=120),
            ],
            hulls=HULLS,
            components=COMPONENTS,
        )
        doc = compute_orders(view)
        creates = orders_of_type(doc, "create_design")
        assert not any(25 in c["slot_fills"] for c in creates)

    def test_high_tech_yields_cruiser_hull_warship(self):
        hulls = [dict(h, available=True) for h in HULLS]  # weap 7 / constr 6
        view = make_view(
            tech_levels={"weapons": 7, "propulsion": 0, "construction": 6, "electronics": 0},
            hulls=hulls,
            components=COMPONENTS,
        )
        doc = compute_orders(view)
        warships = [
            c
            for c in orders_of_type(doc, "create_design")
            if any(f in (5, 6, 8) for f in c["slot_fills"] if f is not None)
        ]
        assert len(warships) == 1
        assert warships[0]["hull_id"] == 6  # Cruiser: most weapon slots

    def test_prefers_torpedoes_against_shielded_enemies(self):
        enemy_design = make_design(
            9, "Shield Wall", owner_id=2, shields=60, beam_attack=20, available=False
        )
        view = make_view(
            ship_designs=[make_design(1, "Scout"), enemy_design],
            hulls=HULLS,
            components=COMPONENTS,
        )
        doc = compute_orders(view)
        warships = [
            c
            for c in orders_of_type(doc, "create_design")
            if 8 in c["slot_fills"]  # Delta Torpedo
        ]
        assert len(warships) == 1
        # Battle Computer paired with the torpedo recipe
        assert 18 in warships[0]["slot_fills"]

    def test_prefers_beams_and_jammer_otherwise(self):
        view = make_view(
            ship_designs=[make_design(1, "Scout")],
            hulls=HULLS,
            components=COMPONENTS,
        )
        doc = compute_orders(view)
        warships = [
            c
            for c in orders_of_type(doc, "create_design")
            if any(f in (5, 6) for f in c["slot_fills"] if f is not None)
        ]
        assert len(warships) == 1
        fills = warships[0]["slot_fills"]
        assert 8 not in fills  # no torpedoes
        assert 20 in fills  # Jammer paired with the beam recipe

    def test_respects_design_cap(self):
        own = [
            make_design(10 + i, f"D{i}", owner_id=1) for i in range(16)
        ]
        view = make_view(
            ship_designs=[make_design(1, "Scout")] + own,
            hulls=HULLS,
            components=COMPONENTS,
        )
        doc = compute_orders(view)
        assert orders_of_type(doc, "create_design") == []

    def test_loads_only_what_fits(self):
        # 120 kT colonizer -> 12,000 colonists, not the default 25,000
        small = make_design(3, "Small Colonizer", is_colonizer=True, cargo_capacity=120)
        home = make_planet(1, x=50, y=50, owner_id=1, population=250_000)
        view = make_view(
            ship_designs=[make_design(1, "Scout"), small],
            my_planets=[home],
            my_fleets=[make_fleet(1, design_id=3, x=50, y=50, colonists=0)],
        )
        doc = compute_orders(view)
        transfers = orders_of_type(doc, "transfer")
        assert transfers and transfers[0]["colonists"] == 12_000


class TestStargates:
    def test_builds_stargate_when_tech_and_enemy_seen(self):
        home = make_planet(1, owner_id=1, population=250_000)
        view = make_view(
            tech_levels={"weapons": 0, "propulsion": 4, "construction": 1, "electronics": 0},
            my_planets=[home],
            scanned_planets=[make_planet(9, x=70, y=70, owner_id=2)],  # enemy seen
        )
        doc = compute_orders(view)
        prod = orders_of_type(doc, "production")
        items = [i for o in prod for i in o["items"]]
        assert any(i["item_type"] == "stargate" for i in items)

    def test_no_stargate_without_propulsion_tech(self):
        home = make_planet(1, owner_id=1, population=250_000)
        view = make_view(
            my_planets=[home],
            scanned_planets=[make_planet(9, x=70, y=70, owner_id=2)],  # enemy seen
        )
        doc = compute_orders(view)
        items = [i for o in orders_of_type(doc, "production") for i in o["items"]]
        assert not any(i["item_type"] == "stargate" for i in items)

    def test_gate_jumps_to_reinforce_threatened_world(self):
        home = make_planet(1, x=10, y=10, owner_id=1, has_stargate=True)
        front = make_planet(2, x=80, y=80, owner_id=1, has_stargate=True)
        view = make_view(
            my_planets=[home, front],
            my_fleets=[make_fleet(5, design_id=4, x=10, y=10)],  # armed, at home gate
            scanned_fleets=[make_fleet(9, design_id=4, x=80, y=80, owner_id=2)],
        )
        doc = compute_orders(view)
        jumps = orders_of_type(doc, "gate_jump")
        assert jumps == [{"type": "gate_jump", "fleet_id": 5, "target_planet_id": 2}]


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


class TestPlanetaryWarfare:
    """M6: bomber design/production, bombing runs, terraforming."""

    BOMB_HULLS = HULLS + [
        make_hull(10, "Bomber", ["engine", "bomb", "bomb", "defense", "electronics"])
    ]
    BOMB_COMPONENTS = COMPONENTS + [
        make_component(
            29, "M-70 Bomb", "bomb",
            bomb_kill_pct=0.012, bomb_min_kill=600, bomb_installations=6,
        )
    ]

    def test_designs_a_bomber_when_bombs_unlock(self):
        view = make_view(hulls=self.BOMB_HULLS, components=self.BOMB_COMPONENTS)
        doc = compute_orders(view)
        designs = [
            o for o in orders_of_type(doc, "create_design") if o["hull_id"] == 10
        ]
        assert len(designs) == 1
        # Both bomb bays filled with the best bomb
        assert designs[0]["slot_fills"][1:3] == [29, 29]

    def test_builds_and_sends_a_bomber_at_an_enemy_planet(self):
        home = make_planet(1, owner_id=1, population=250_000, starbase={"design_id": 3})
        enemy = make_planet(9, x=70, y=70, owner_id=2, population=50_000)
        bomber = make_design(
            30, "Bomber B24", hull_id=10, bomb_kill_pct=0.024, bomb_min_kill=1200,
        )
        view = make_view(
            ship_designs=DESIGNS + [bomber],
            hulls=self.BOMB_HULLS,
            components=self.BOMB_COMPONENTS,
            my_planets=[home],
            scanned_planets=[enemy],
        )
        doc = compute_orders(view)
        items = [i for o in orders_of_type(doc, "production") for i in o["items"]]
        assert any(
            i["item_type"] == "ship" and i.get("design_id") == 30 for i in items
        )

        # An existing bomber flies at the enemy world instead of idling
        view["my_fleets"] = [make_fleet(7, design_id=30, x=10, y=10)]
        doc = compute_orders(view)
        moves = orders_of_type(doc, "move")
        assert any(
            m["fleet_id"] == 7
            and m.get("destination_x") == 70
            and m.get("destination_y") == 70
            for m in moves
        )

    def test_terraforms_only_when_tech_unlocks_the_axis(self):
        home = make_planet(1, owner_id=1, population=250_000, gravity=40)
        view = make_view(my_planets=[home])  # biotech 0: no terraforming
        items = [i for o in orders_of_type(compute_orders(view), "production") for i in o["items"]]
        assert not any(i["item_type"].startswith("terraform") for i in items)

        view = make_view(
            my_planets=[home],
            tech_levels={
                "weapons": 0, "propulsion": 2, "construction": 1,
                "electronics": 0, "biotechnology": 2, "energy": 0,
            },
        )
        items = [i for o in orders_of_type(compute_orders(view), "production") for i in o["items"]]
        # gravity is off-ideal and propulsion+biotech are up: queue it
        assert any(i["item_type"] == "terraform_gravity" for i in items)
        # temperature/radiation are already ideal here
        assert not any(i["item_type"] == "terraform_temperature" for i in items)


class TestResearchLadder:
    def test_colonization_first_then_the_ladder(self):
        home = make_planet(1, owner_id=1, population=250_000)
        # No colony design available yet -> construction
        view = make_view(
            my_planets=[home],
            ship_designs=[make_design(1, "Scout")],
            research_field="none",
        )
        assert orders_of_type(compute_orders(view), "research")[0]["field"] == "construction"

        # With a colonizer, the ladder starts at weapons...
        view = make_view(my_planets=[home], research_field="none")
        assert orders_of_type(compute_orders(view), "research")[0]["field"] == "weapons"

    def test_ladder_climbs_past_weapons_to_later_milestone_tech(self):
        home = make_planet(1, owner_id=1, population=250_000)
        levels = {
            "weapons": 4, "propulsion": 0, "construction": 1,
            "electronics": 0, "biotechnology": 0, "energy": 0,
        }
        view = make_view(my_planets=[home], tech_levels=levels, research_field="none")
        # weapons 4 satisfied -> construction (the Bomber hull needs 4)
        assert orders_of_type(compute_orders(view), "research")[0]["field"] == "construction"

        levels = {**levels, "construction": 4}
        view = make_view(my_planets=[home], tech_levels=levels, research_field="none")
        # then biotechnology, which gates terraforming and smart bombs
        assert orders_of_type(compute_orders(view), "research")[0]["field"] == "biotechnology"


class TestMinefieldAvoidance:
    """M7: each field kind carries its own safe warp in the view."""

    def _view_with_field(self, **field):
        home = make_planet(1, x=10, y=10, owner_id=1, population=250_000)
        target = make_planet(7, x=90, y=10, hab=90)
        base = {
            "id": 1,
            "owner_id": 2,
            "x": 50,
            "y": 10,
            "num_mines": 400,
            "kind": "standard",
            "radius": 20.0,
            "safe_warp": 4,
        }
        base.update(field)
        return make_view(
            my_planets=[home],
            # A light load, so fuel never becomes the binding limit and the
            # warp we observe is the minefield clamp
            my_fleets=[make_fleet(3, design_id=2, x=10, y=10, colonists=100)],
            scanned_planets=[target],
            minefields=[base],
        )

    def test_slows_to_the_field_kinds_safe_warp(self):
        doc = compute_orders(self._view_with_field())
        move = orders_of_type(doc, "move")[0]
        assert move["waypoints"][0]["warp_speed"] == 4

        # A speed trap on the same path forces a slower crawl
        doc = compute_orders(
            self._view_with_field(kind="speed_trap", safe_warp=2)
        )
        move = orders_of_type(doc, "move")[0]
        assert move["waypoints"][0]["warp_speed"] == 2

    def test_ignores_own_and_distant_fields(self):
        doc = compute_orders(self._view_with_field(owner_id=1, safe_warp=1))
        move = orders_of_type(doc, "move")[0]
        assert move["waypoints"][0]["warp_speed"] > 1

        doc = compute_orders(
            self._view_with_field(y=500, kind="speed_trap", safe_warp=2)
        )
        move = orders_of_type(doc, "move")[0]
        assert move["waypoints"][0]["warp_speed"] > 2
