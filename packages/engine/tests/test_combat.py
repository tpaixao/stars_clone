"""Tests for combat (beams vs torpedoes), bombardment, and victory."""

import pytest

from stars.engine import rules, shipyard
from stars.engine.combat import _torpedo_accuracy, process_combat
from stars.engine.planetary import defense_coverage, process_bombing
from stars.engine.scoring import check_victory
from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.models.fleet import Fleet, Ship


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=3)
    return game, game.players[0], game.players[1]


def register(game, name, hull_id, fills, owner_id=None):
    """Compile and register a design directly (bypasses order validation)."""
    design = shipyard.compile_design(
        name,
        shipyard.HULLS[hull_id],
        fills,
        design_id=game.allocate_design_id(),
        owner_id=owner_id,
    )
    game.ship_designs[design.id] = design
    return design


# Test recipes (component ids: 1 Settler's Delight engine, 5 Laser,
# 6 X-Ray Laser, 8 Delta Torpedo, 9 Heavy Blaster, 10 Tritanium Armor,
# 12 Neutronium Armor, 13 Mole-skin Shield, 15 Bear Neutrino Shield,
# 18 Battle Computer, 20 Jammer 20, 25 Colonization Module)

def beam_frigate(game):
    # beam 10, armor 55, shields 0
    return register(game, "Beam Frigate", 4, [1, 5, 5, 10, None])


def big_cruiser(game):
    # beam 200, armor 410, shields 0
    return register(game, "Cruiser", 6, [1, 1, 9, 9, 9, 9, 12, 12, 12, None, None])


def colony_ship(game):
    # is_colonizer, cargo 50 kT
    return register(game, "Colony Ship", 2, [1, 25, None])


def scout(game):
    return game.ship_designs[1]  # shared starter Pathfinder


def add_fleet(game, player, design, x, y, count=1, colonists=0):
    ships = [
        Ship(
            id=game.allocate_ship_id(),
            design_id=design.id,
            fuel=design.fuel_capacity,
            cargo_colonists=colonists,
        )
        for _ in range(count)
    ]
    fleet = Fleet(
        id=game.allocate_fleet_id(),
        name=f"{player.name} {design.name}s",
        owner_id=player.id,
        x=x,
        y=y,
        ships=ships,
    )
    game.add_fleet(fleet)
    return fleet


class TestCombat:
    def test_stronger_side_wins(self):
        game, alice, bob = make_game()
        strong = add_fleet(game, alice, big_cruiser(game), 50, 50)
        weak = add_fleet(game, bob, beam_frigate(game), 50, 50)

        process_combat(game)

        assert game.get_fleet(strong.id) is not None
        assert game.get_fleet(weak.id) is None
        assert any(e.kind == "combat" for e in game.events)

    def test_armed_winner_destroys_unarmed_survivors(self):
        game, alice, bob = make_game()
        warship = add_fleet(game, alice, beam_frigate(game), 50, 50)
        scout_fleet = add_fleet(game, bob, scout(game), 50, 50)

        process_combat(game)

        assert game.get_fleet(warship.id) is not None
        assert game.get_fleet(scout_fleet.id) is None

    def test_same_owner_fleets_do_not_fight(self):
        game, alice, bob = make_game()
        f1 = add_fleet(game, alice, beam_frigate(game), 50, 50)
        f2 = add_fleet(game, alice, scout(game), 50, 50)

        process_combat(game)

        assert game.get_fleet(f1.id) is not None
        assert game.get_fleet(f2.id) is not None

    def test_unarmed_fleets_do_not_fight(self):
        game, alice, bob = make_game()
        s1 = add_fleet(game, alice, scout(game), 50, 50)
        s2 = add_fleet(game, bob, scout(game), 50, 50)

        process_combat(game)

        # Two unarmed sides: nobody can shoot, both survive
        assert game.get_fleet(s1.id) is not None
        assert game.get_fleet(s2.id) is not None

    def test_distant_fleets_do_not_fight(self):
        game, alice, bob = make_game()
        f1 = add_fleet(game, alice, beam_frigate(game), 50, 50)
        f2 = add_fleet(game, bob, beam_frigate(game), 80, 80)

        process_combat(game)

        assert game.get_fleet(f1.id) is not None
        assert game.get_fleet(f2.id) is not None

    def test_combat_is_seeded_deterministic(self):
        def run():
            game, alice, bob = make_game()
            torp = register(
                game, "Torp Destroyer", 5, [1, 8, 8, 8, 10, 10, 18]
            )
            add_fleet(game, alice, torp, 50, 50, count=2)
            add_fleet(game, bob, big_cruiser(game), 50, 50, count=2)
            process_combat(game)
            return sorted(
                (f.owner_id, len(f.ships), sum(s.damage for s in f.ships))
                for f in game.fleets
            )

        assert run() == run()


class TestBeamsVsTorpedoes:
    def test_torpedoes_fire_during_standoff_before_beams(self):
        """A torpedo ship that kills inside the standoff window takes no
        return fire from a beam-only enemy."""
        game, alice, bob = make_game()
        # Delta Torpedo x3: torpedo 75, accuracy 0.75
        torp = register(game, "Torp Destroyer", 5, [1, 8, 8, 8, None, None, None])
        attacker = add_fleet(game, alice, torp, 50, 50)
        defender = add_fleet(game, bob, beam_frigate(game), 50, 50)

        process_combat(game)

        # Worst case torpedo damage 75*0.75*0.8 = 45/round: the 55-armor
        # frigate is dead by round 2, before its beams ever engage.
        assert game.get_fleet(defender.id) is None
        assert game.get_fleet(attacker.id) is not None
        assert all(s.damage == 0 for s in attacker.ships)

    def test_shields_absorb_beams_and_leave_armor_untouched(self):
        game, alice, bob = make_game()
        # X-Ray x2 (beam 20), Mole-skin x2 (shields 20), armor 40
        shielded = register(game, "Shielded Frigate", 4, [1, 6, 6, 13, 13])
        # Single laser (beam 5), armor 40
        popgun = register(game, "Popgun Frigate", 4, [1, 5, None, None, None])
        defender = add_fleet(game, alice, shielded, 50, 50)
        add_fleet(game, bob, popgun, 50, 50)

        process_combat(game)

        # The popgun (max 6/round for the ~3 rounds it lives) never gets
        # through 20 shields, so the winner's armor damage stays 0 —
        # i.e. shields fully regenerate for the next battle.
        assert game.get_fleet(defender.id) is not None
        assert all(s.damage == 0 for s in defender.ships)

    def test_torpedoes_pierce_shields(self):
        game, alice, bob = make_game()
        # Torpedo 120 acc 0.75 + Battle Computer -> 0.90
        torp = register(game, "Torp Cruiser", 6, [1, 1, 8, 8, 8, 8, 10, 10, 10, 18, None])
        # Bear shields x3 (180 shields) + armor 200, token laser to stay armed
        turtle = register(game, "Turtle", 6, [1, 1, 5, None, None, None, 15, 15, 15, None, None])
        attacker = add_fleet(game, alice, torp, 50, 50)
        defender = add_fleet(game, bob, turtle, 50, 50)

        process_combat(game)

        # Half of every torpedo volley lands straight on armor, so the
        # turtle dies long before its 180 shields would have been ground
        # down; its own laser barely scratches the attacker.
        assert game.get_fleet(defender.id) is None
        assert game.get_fleet(attacker.id) is not None

    def test_accuracy_duel_computer_vs_jammer(self):
        game, alice, bob = make_game()
        torp = register(game, "Torp", 5, [1, 8, None, None, None, None, 18])
        jammed = register(game, "Jammer Ship", 5, [1, 5, None, None, None, None, 20])
        plain = register(game, "Plain", 5, [1, 5, None, None, None, None, None])

        # Delta Torpedo base 0.75 + computer 0.15 = 0.90 vs plain target
        assert _torpedo_accuracy(0.75, torp, plain) == pytest.approx(0.90)
        # Jammer knocks 0.15 back off
        assert _torpedo_accuracy(0.75, torp, jammed) == pytest.approx(0.75)

    def test_accuracy_clamped(self):
        game, alice, bob = make_game()
        torp = register(game, "Torp", 5, [1, 7, None, None, None, None, None])
        jam = register(
            game, "Jam", 5, [1, 5, None, None, None, None, 20]
        )
        # Beta 0.65 - 0.15 jammer = 0.50 (inside the clamp)
        acc = _torpedo_accuracy(0.65, torp, jam)
        assert rules.TORPEDO_ACCURACY_MIN <= acc <= rules.TORPEDO_ACCURACY_MAX

    def test_battle_scan_reveals_designs(self):
        game, alice, bob = make_game()
        alice_design = beam_frigate(game)
        bob_design = big_cruiser(game)
        add_fleet(game, alice, alice_design, 50, 50)
        add_fleet(game, bob, bob_design, 50, 50)

        process_combat(game)

        assert bob_design.id in alice.known_enemy_designs
        assert alice_design.id in bob.known_enemy_designs


def bomber(game):
    # Bomber hull, M-70 x2: kill 2.4%, min kill 1200, 12 installations
    return register(game, "Bomber", 10, [1, 29, 29, None, None])


class TestBombing:
    def test_bombing_kills_colonists(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.starbase = None  # test raw bombing, post-starbase fall
        design = bomber(game)
        add_fleet(game, alice, design, bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombing(game)

        # No defenses: the full kill fraction lands
        expected = int(pop_before * design.bomb_kill_pct)
        assert bob_home.population == pop_before - expected

    def test_armed_non_bombers_cannot_bomb(self):
        """Fidelity change (M6): guns don't hurt planets, only bombs do."""
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.starbase = None
        add_fleet(game, alice, big_cruiser(game), bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombing(game)

        assert bob_home.population == pop_before

    def test_defense_coverage_mitigates(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.starbase = None
        bob_home.defenses = 50
        design = bomber(game)
        add_fleet(game, alice, design, bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombing(game)

        coverage = defense_coverage(bob, 50)
        assert 0.3 < coverage < 0.5  # 50 SDI units ≈ 39%
        expected = int(pop_before * design.bomb_kill_pct * (1 - coverage))
        assert bob_home.population == pop_before - expected

    def test_minimum_kill_floor(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.starbase = None
        bob_home.population = 10_000  # 2.4% would be only 240
        design = bomber(game)
        add_fleet(game, alice, design, bob_home.x, bob_home.y)

        process_bombing(game)

        assert bob_home.population == 10_000 - design.bomb_min_kill

    def test_bombs_destroy_installations(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.starbase = None
        bob_home.mines = 10
        bob_home.factories = 10
        bob_home.defenses = 0
        design = bomber(game)
        add_fleet(game, alice, design, bob_home.x, bob_home.y)

        process_bombing(game)

        destroyed = (10 + 10 + 0) - (
            bob_home.mines + bob_home.factories + bob_home.defenses
        )
        assert destroyed == design.bomb_installations

    def test_armed_defender_blocks_bombing(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.starbase = None
        add_fleet(game, alice, bomber(game), bob_home.x, bob_home.y)
        add_fleet(game, bob, beam_frigate(game), bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombing(game)

        assert bob_home.population == pop_before

    def test_extinction_reverts_planet_and_halves_infrastructure(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.starbase = None
        bob_home.population = 1000  # under the 1200 minimum kill
        bob_home.mines = 20
        bob_home.factories = 20
        add_fleet(game, alice, bomber(game), bob_home.x, bob_home.y)

        process_bombing(game)

        assert bob_home.population == 0
        assert bob_home.owner_id is None
        # 12 installations bombed away, then the ruins halve
        assert bob_home.mines + bob_home.factories < 20


class TestVictory:
    def test_elimination_and_win(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.owner_id = None
        bob_home.population = 0
        # Bob's scout survives but can't colonize -> eliminated
        check_victory(game)

        assert bob.eliminated
        assert game.status == "finished"
        assert game.winner_id == alice.id

    def test_loaded_colonizer_prevents_elimination(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.owner_id = None
        bob_home.population = 0
        add_fleet(game, bob, colony_ship(game), 10, 10, colonists=5000)

        check_victory(game)

        assert not bob.eliminated
        assert game.status == "active"

    def test_planet_fraction_win(self):
        game, alice, bob = make_game()
        # M8: threshold wins wait out the min_turns grace period (an
        # elimination win does not — see test_elimination_and_win).
        game.turn = game.victory_conditions.min_turns
        planets = game.galaxy.planets
        for planet in planets[: int(len(planets) * 0.7)]:
            if planet.owner_id is None:
                planet.owner_id = alice.id
                planet.population = 1000

        check_victory(game)

        assert game.status == "finished"
        assert game.winner_id == alice.id


class TestScriptedWar:
    def test_war_to_elimination(self):
        """Full turn loop: Alice's cruisers crack the starbase, then her
        bombers wipe out Bob."""
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.population = 20_000  # small colony, quick war
        add_fleet(game, alice, big_cruiser(game), bob_home.x, bob_home.y, count=3)
        add_fleet(game, alice, bomber(game), bob_home.x, bob_home.y, count=2)
        # Remove Bob's scout so elimination is clean
        for f in list(game.fleets):
            if f.owner_id == bob.id:
                game.remove_fleet(f.id)

        for _ in range(25):
            TurnProcessor(game).process_full_turn([])
            if game.status == "finished":
                break

        assert bob.eliminated
        assert game.status == "finished"
        assert game.winner_id == alice.id
        assert any(e.kind == "victory" for e in game.events)
