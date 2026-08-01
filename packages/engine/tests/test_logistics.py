"""M7 logistics & intel: cloaking, penetrating scanners, mine types,
sweeping, SD detonation, remote mining, and scrapping."""

import pytest

from stars.engine import minefields, racewizard, rules, shipyard
from stars.engine.game import create_new_game
from stars.engine.mining import mine_yield, process_remote_mining
from stars.engine.scanner import Scanner
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.fleet import Fleet, Ship, Waypoint, WaypointTask
from stars.models.minefield import Minefield
from stars.models.orders import (
    DetonateMinefieldsOrder,
    PlayerOrders,
    RemoteMineOrder,
    ScrapFleetOrder,
)


def make_game(seed=3):
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=seed)
    return game, game.players[0], game.players[1]


def register(game, name, hull_id, fills, owner_id=None):
    design = shipyard.compile_design(
        name,
        shipyard.HULLS[hull_id],
        fills,
        design_id=game.allocate_design_id(),
        owner_id=owner_id,
    )
    game.ship_designs[design.id] = design
    return design


def add_fleet(game, player, design, x, y, count=1):
    ships = [
        Ship(
            id=game.allocate_ship_id(),
            design_id=design.id,
            fuel=design.fuel_capacity,
        )
        for _ in range(count)
    ]
    fleet = Fleet(
        id=game.allocate_fleet_id(),
        name=f"{player.name} {design.name}",
        owner_id=player.id,
        x=x,
        y=y,
        ships=ships,
    )
    game.add_fleet(fleet)
    return fleet


def scan_for(game, player):
    return Scanner(game.ship_designs).calculate_visibility(
        game.galaxy, game.fleets, player, game.minefields
    )


class TestCloaking:
    def test_cloak_shrinks_detection_range(self):
        game, alice, bob = make_game()
        # Scout hull: engine / electronics / general
        plain = register(game, "Plain Scout", 1, [1, 16, None])
        cloaked = register(game, "Ghost", 1, [1, 35, None])  # Stealth Cloak 35%
        assert cloaked.cloak == pytest.approx(0.35)

        watcher = add_fleet(game, alice, plain, 0, 90)
        scan_range = watcher.get_scanner_range(game.ship_designs)
        # Sits inside normal range but outside the cloak-reduced range
        distance = scan_range * 0.8
        spy = add_fleet(game, bob, cloaked, distance, 90)

        seen = scan_for(game, alice).visible_fleets
        assert spy not in seen

        # An uncloaked ship at the same spot IS seen
        loud = add_fleet(game, bob, plain, distance, 90)
        assert loud in scan_for(game, alice).visible_fleets

    def test_tachyon_detector_claws_range_back(self):
        game, alice, bob = make_game()
        plain = register(game, "Plain Scout", 1, [1, 17, None])  # Rhino 60 LY
        cloaked = register(game, "Ghost", 1, [1, 35, None])
        watcher = add_fleet(game, alice, plain, 0, 90)
        # Sits at 80% of the plain scanner's reach: inside it, but outside
        # the 35%-cloak-reduced reach (60 * 0.65 = 39 < 48)
        distance = watcher.get_scanner_range(game.ship_designs) * 0.8
        spy = add_fleet(game, bob, cloaked, distance, 90)
        assert spy not in scan_for(game, alice).visible_fleets

        # Cruiser carrying a Rhino Scanner and a Tachyon Detector
        hunter_design = register(
            game, "Hunter", 6, [1, 1, None, None, None, None, None, None, None, 37, 17]
        )
        add_fleet(game, alice, hunter_design, 0, 90)
        # 35% cloak - 30% tachyon = 5% effective: the spy pops into view
        assert spy in scan_for(game, alice).visible_fleets

    def test_weakest_ship_sets_fleet_cloak(self):
        game, alice, bob = make_game()
        plain = register(game, "Plain Scout", 1, [1, 16, None])
        cloaked = register(game, "Ghost", 1, [1, 35, None])
        watcher = add_fleet(game, alice, plain, 0, 90)
        distance = watcher.get_scanner_range(game.ship_designs) * 0.8

        mixed = add_fleet(game, bob, cloaked, distance, 90)
        mixed.ships.append(
            Ship(id=game.allocate_ship_id(), design_id=plain.id)
        )

        # One uncloaked hull gives the whole fleet away
        assert mixed.get_cloak(game.ship_designs) == 0.0
        assert mixed in scan_for(game, alice).visible_fleets


class TestPenetratingScanners:
    """Normal scanners spot a world and its flag; reading what is built on
    it takes a penetrating scanner in range."""

    def snooper(self, game):
        # Snooper Scanner: 150 LY normal, 75 LY penetrating
        return register(game, "Snoop", 5, [1, None, None, None, None, None, 38])

    def test_penetrating_range_unlocks_planet_internals(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        target.mines = 12
        target.factories = 9

        # Out past the penetrating range but inside normal range: surface
        # detail only
        far = add_fleet(game, alice, self.snooper(game), target.x + 100, target.y)
        view = Serializer().turn_result_to_dict(
            game, alice.id, scan_for(game, alice)
        )
        scanned = next(p for p in view["scanned_planets"] if p["id"] == target.id)
        assert scanned["detail"] == "surface"
        assert scanned["owner_id"] == bob.id  # who owns it is plain to see
        assert scanned["population"] > 0
        assert scanned["mines"] == 0  # internals hidden
        assert scanned["factories"] == 0

        # Close the range: the penetrating scanner reads the internals
        far.x, far.y = target.x + 50, target.y
        view = Serializer().turn_result_to_dict(
            game, alice.id, scan_for(game, alice)
        )
        scanned = next(p for p in view["scanned_planets"] if p["id"] == target.id)
        assert scanned["detail"] == "full"
        assert scanned["mines"] == 12
        assert scanned["factories"] == 9

    def test_penetrating_sweep_pierces_cloaks(self):
        """Nothing hides inside a penetrating scanner's (shorter) range."""
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        # A design that only penetrates: no normal scanning at all, so the
        # detection below can only come from the penetrating sweep.
        prober = register(game, "Prober", 5, [1, None, None, None, None, None, 38])
        prober.scanner_range = 0.0
        add_fleet(game, alice, prober, target.x + 50, target.y)

        # Super-Stealth Cloak (65%) would beat any normal scanner here
        ghost_design = register(game, "Ghost", 1, [1, 36, None])
        ghost = add_fleet(game, bob, ghost_design, target.x + 20, target.y)

        scan = scan_for(game, alice)

        assert target.id in scan.penetrating_planet_ids
        assert ghost in scan.visible_fleets

    def test_cloaks_still_work_beyond_penetrating_range(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        prober = register(game, "Prober", 5, [1, None, None, None, None, None, 38])
        prober.scanner_range = 0.0
        add_fleet(game, alice, prober, target.x, target.y + 200)

        ghost_design = register(game, "Ghost", 1, [1, 36, None])
        # 100 LY out: past the 75 LY penetrating sweep
        ghost = add_fleet(game, bob, ghost_design, target.x, target.y + 100)

        assert ghost not in scan_for(game, alice).visible_fleets

    def test_pierced_fleets_keep_their_design_secrets(self):
        """Seeing a hull is not the same as knowing what is in it: full
        stats still need a battle (the battle-scan rule)."""
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        prober = register(game, "Prober", 5, [1, None, None, None, None, None, 38])
        prober.scanner_range = 0.0
        add_fleet(game, alice, prober, target.x + 50, target.y)
        # Bob's own design — a shared (owner_id None) design would be
        # public to everyone and never exercise the redaction path.
        ghost_design = register(game, "Ghost", 1, [1, 36, None], owner_id=bob.id)
        add_fleet(game, bob, ghost_design, target.x + 20, target.y)

        view = Serializer().turn_result_to_dict(game, alice.id, scan_for(game, alice))

        seen = next(d for d in view["ship_designs"] if d["id"] == ghost_design.id)
        assert seen["name"] == "Ghost"  # name and hull are visible
        assert seen["hull_id"] == ghost_design.hull_id
        assert seen["cloak"] == 0.0  # stats stay redacted until met in battle
        assert seen["armor"] == 0


class TestMineTypes:
    def test_heavy_mines_hit_harder_in_a_smaller_cloud(self):
        assert minefields.minefield_radius(400, "heavy") < minefields.minefield_radius(
            400, "standard"
        )
        assert (
            rules.MINE_TYPES["heavy"]["hit_damage"]
            > rules.MINE_TYPES["standard"]["hit_damage"]
        )

    def test_speed_trap_catches_slower_fleets(self):
        game, alice, bob = make_game()
        game.add_minefield(
            Minefield(
                id=1, owner_id=bob.id, x=50, y=50, num_mines=2500, kind="speed_trap"
            )
        )
        design = register(game, "Runner", 4, [1, 5, 5, 10, None])
        fleet = add_fleet(game, alice, design, 10, 50)
        # Warp 3 is safe in a standard field but trips a speed trap (safe 2)
        segments = [(fleet, 10.0, 50.0, 90.0, 50.0, 3)]

        minefields.process_mine_strikes(game, segments)

        assert any(e.kind == "mine_strike" for e in game.events)
        assert sum(s.damage for s in fleet.ships) > 0

    def test_design_lays_its_dispensers_kind(self):
        game, alice, bob = make_game()
        # Freighter with a Heavy Dispenser
        design = register(game, "Heavy Layer", 3, [1, 31, None, None])
        assert design.mine_type == "heavy"
        fleet = add_fleet(game, alice, design, 40, 40)
        fleet.laying_mines = True

        minefields.process_mine_laying(game)

        assert [f.kind for f in game.minefields] == ["heavy"]


class TestSweeping:
    def test_beams_sweep_enemy_mines(self):
        game, alice, bob = make_game()
        field = Minefield(id=1, owner_id=bob.id, x=50, y=50, num_mines=400)
        game.add_minefield(field)
        # X-Ray Laser x2 = 20 beam attack -> 20 mines/turn
        design = register(game, "Sweeper", 4, [1, 6, 6, 10, None])
        add_fleet(game, alice, design, 50, 50)

        minefields.process_mine_sweeping(game)

        assert field.num_mines == 400 - 20
        assert any(e.kind == "mine_sweep" for e in game.events)

    def test_torpedo_boats_cannot_sweep(self):
        game, alice, bob = make_game()
        field = Minefield(id=1, owner_id=bob.id, x=50, y=50, num_mines=400)
        game.add_minefield(field)
        design = register(game, "Torp", 5, [1, 8, 8, 8, None, None, None])
        add_fleet(game, alice, design, 50, 50)

        minefields.process_mine_sweeping(game)

        assert field.num_mines == 400

    def test_moving_fleets_do_not_sweep(self):
        game, alice, bob = make_game()
        field = Minefield(id=1, owner_id=bob.id, x=50, y=50, num_mines=400)
        game.add_minefield(field)
        design = register(game, "Sweeper", 4, [1, 6, 6, 10, None])
        fleet = add_fleet(game, alice, design, 50, 50)
        from stars.models.fleet import Waypoint

        fleet.waypoints = [Waypoint(80, 80, 5)]

        minefields.process_mine_sweeping(game)

        assert field.num_mines == 400

    def test_friendly_fields_are_not_swept(self):
        game, alice, bob = make_game()
        bob.relations[alice.id] = "friend"
        field = Minefield(id=1, owner_id=bob.id, x=50, y=50, num_mines=400)
        game.add_minefield(field)
        design = register(game, "Sweeper", 4, [1, 6, 6, 10, None])
        add_fleet(game, alice, design, 50, 50)

        minefields.process_mine_sweeping(game)

        assert field.num_mines == 400


class TestSpaceDemolition:
    def test_sd_lays_denser_fields(self):
        game, alice, bob = make_game()
        alice.race.prt = "SD"
        design = register(game, "Layer", 3, [1, 26, None, None])  # 40 mines/turn
        fleet = add_fleet(game, alice, design, 40, 40)
        fleet.laying_mines = True

        minefields.process_mine_laying(game)

        assert game.minefields[0].num_mines == int(
            40 * rules.SD_MINE_LAYING_FACTOR
        )

    def test_detonation_damages_fleets_inside(self):
        game, alice, bob = make_game()
        alice.race.prt = "SD"
        game.add_minefield(
            Minefield(id=1, owner_id=alice.id, x=50, y=50, num_mines=900)
        )
        victim_design = register(game, "Victim", 4, [1, 5, 5, 10, None])
        victim = add_fleet(game, bob, victim_design, 55, 50)
        far = add_fleet(game, bob, victim_design, 200, 200)

        processor = TurnProcessor(game)
        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[DetonateMinefieldsOrder()],
            )
        )

        assert result.order_results[0].success
        assert game.minefields == []
        assert game.get_fleet(victim.id) is None  # 300 damage vs 55 armor
        assert game.get_fleet(far.id) is not None
        assert any(e.kind == "mine_detonation" for e in game.events)

    def test_only_sd_may_detonate(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)

        error = processor.validate_detonate_order(
            DetonateMinefieldsOrder(), alice.id
        )

        assert error is not None and "Space Demolition" in error

    def test_sd_is_priced_by_the_wizard(self):
        game, alice, bob = make_game()
        base, errors = racewizard.validate_race(alice.race)
        assert not errors
        alice.race.prt = "SD"
        remaining, errors = racewizard.validate_race(alice.race)
        assert not errors
        assert remaining == base - racewizard.PRT_COSTS["SD"]


class TestRemoteMining:
    def miner(self, game):
        # Mini-Miner hull with two Robo-Miners: 8 kT/turn of ore
        return register(game, "Miner", 11, [1, 33, 33, None])

    def test_robots_dig_uninhabited_planets(self):
        game, alice, bob = make_game()
        target = next(p for p in game.galaxy.planets if p.owner_id is None)
        target.ironium = 100
        target.surface_ironium = 0
        design = self.miner(game)
        fleet = add_fleet(game, alice, design, target.x, target.y)
        fleet.remote_mining = True

        TurnProcessor(game).process_full_turn([])

        expected = mine_yield(target, design.mining_rate)["ironium"]
        assert expected > 0
        assert target.surface_ironium == expected
        assert any(e.kind == "remote_mining" for e in game.events)

    def test_robots_refuse_inhabited_planets(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        before = target.surface_ironium
        design = self.miner(game)
        fleet = add_fleet(game, alice, design, target.x, target.y)
        fleet.remote_mining = True

        # The mining phase alone, so the planet's own colonist mining
        # (which runs in the economy phase) cannot muddy the result.
        process_remote_mining(game)

        assert target.surface_ironium == before

    def test_remote_mine_waypoint_task_digs_on_arrival(self):
        """Fly-and-mine in one order: the robots work the turn they land."""
        game, alice, bob = make_game()
        target = next(
            p
            for p in game.galaxy.planets
            if p.owner_id is None and p.ironium > 30
        )
        target.surface_ironium = 0
        home = game.galaxy.get_planet(alice.home_world_id)
        design = self.miner(game)
        fleet = add_fleet(game, alice, design, home.x, home.y)
        fleet.waypoints = [
            Waypoint(
                target.x,
                target.y,
                warp_speed=5,
                task=WaypointTask(kind="remote_mine", planet_id=target.id),
            )
        ]

        processor = TurnProcessor(game)
        for _ in range(12):
            processor.process_full_turn([])
            if fleet.remote_mining:
                break

        assert fleet.remote_mining
        # Mining runs after the waypoint phase, so ore lands the same turn
        assert target.surface_ironium > 0
        assert any(e.kind == "remote_mining" for e in game.events)

    def test_idle_miner_says_so(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)  # inhabited
        fleet = add_fleet(game, alice, self.miner(game), home.x, home.y)
        fleet.remote_mining = True

        process_remote_mining(game)

        assert any(e.kind == "mining_idle" for e in game.events)

    def test_order_requires_robots(self):
        game, alice, bob = make_game()
        scout = game.ship_designs[1]
        fleet = add_fleet(game, alice, scout, 50, 50)
        processor = TurnProcessor(game)

        error = processor.validate_remote_mine_order(
            RemoteMineOrder(fleet_id=fleet.id, active=True), alice.id
        )

        assert error is not None and "mining robots" in error

    def test_mining_depletes_the_deposit(self):
        game, alice, bob = make_game()
        target = next(p for p in game.galaxy.planets if p.owner_id is None)
        target.ironium = 100
        design = register(game, "Big Miner", 11, [1, 34, 34, None])  # 24 kT
        fleet = add_fleet(game, alice, design, target.x, target.y)
        fleet.remote_mining = True

        for _ in range(6):
            TurnProcessor(game).process_full_turn([])

        assert target.ironium < 100
        assert target.surface_ironium > 0


class TestScrapping:
    def test_scrapping_recovers_minerals(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)  # has a starbase
        design = register(game, "Old Frigate", 4, [1, 5, 5, 10, None])
        fleet = add_fleet(game, alice, design, home.x, home.y)
        before = home.surface_ironium

        processor = TurnProcessor(game)
        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[ScrapFleetOrder(fleet_id=fleet.id, planet_id=home.id)],
            )
        )

        assert result.order_results[0].success
        assert game.get_fleet(fleet.id) is None
        expected = int(design.cost_ironium * rules.SCRAP_RECOVERY_STARBASE)
        assert home.surface_ironium == before + expected
        assert any(e.kind == "scrapped" for e in game.events)

    def test_starbase_recovers_more_than_bare_orbit(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        home.starbase = None
        design = register(game, "Old Frigate", 4, [1, 5, 5, 10, None])
        fleet = add_fleet(game, alice, design, home.x, home.y)
        before = home.surface_ironium

        TurnProcessor(game).process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[ScrapFleetOrder(fleet_id=fleet.id, planet_id=home.id)],
            )
        )

        bare = home.surface_ironium - before
        assert bare == int(design.cost_ironium * rules.SCRAP_RECOVERY)
        assert bare < int(design.cost_ironium * rules.SCRAP_RECOVERY_STARBASE)

    def test_cannot_scrap_at_someone_elses_planet(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        design = register(game, "Frigate", 4, [1, 5, 5, 10, None])
        fleet = add_fleet(game, alice, design, target.x, target.y)
        processor = TurnProcessor(game)

        error = processor.validate_scrap_order(
            ScrapFleetOrder(fleet_id=fleet.id, planet_id=target.id), alice.id
        )

        assert error is not None and "not owned" in error


class TestSerialization:
    def test_m7_fields_roundtrip(self):
        game, alice, bob = make_game()
        design = register(game, "Ghost Miner", 11, [43, 33, 34, 35], owner_id=alice.id)
        fleet = add_fleet(game, alice, design, 50, 50)
        fleet.remote_mining = True
        game.add_minefield(
            Minefield(id=1, owner_id=alice.id, x=10, y=10, num_mines=100, kind="heavy")
        )

        serializer = Serializer()
        data = serializer.game_to_dict(game)
        reloaded = serializer.dict_to_game(data)

        assert serializer.game_to_dict(reloaded) == data
        assert reloaded.minefields[0].kind == "heavy"
        assert reloaded.get_fleet(fleet.id).remote_mining
        assert reloaded.ship_designs[design.id].mining_rate == design.mining_rate
        assert reloaded.ship_designs[design.id].cloak == design.cloak

    def test_view_reports_mine_kind_and_safe_warp(self):
        game, alice, bob = make_game()
        game.add_minefield(
            Minefield(
                id=1, owner_id=alice.id, x=10, y=10, num_mines=400, kind="speed_trap"
            )
        )

        view = Serializer().turn_result_to_dict(game, alice.id, scan_for(game, alice))

        entry = view["minefields"][0]
        assert entry["kind"] == "speed_trap"
        assert entry["safe_warp"] == rules.MINE_TYPES["speed_trap"]["safe_warp"]
        assert entry["radius"] == pytest.approx(
            minefields.minefield_radius(400, "speed_trap")
        )
