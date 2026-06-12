"""Tests for combat, bombardment, and victory conditions."""

from stars.engine import designs
from stars.engine.combat import (
    check_victory,
    process_bombardment,
    process_combat,
)
from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.models.fleet import Fleet, Ship
from stars.models.orders import MoveOrder, PlayerOrders


def make_game():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=3)
    return game, game.players[0], game.players[1]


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
        strong = add_fleet(game, alice, designs.CRUISER, 50, 50)
        weak = add_fleet(game, bob, designs.FRIGATE, 50, 50)

        process_combat(game)

        assert game.get_fleet(strong.id) is not None
        assert game.get_fleet(weak.id) is None
        assert any(e.kind == "combat" for e in game.events)

    def test_armed_winner_destroys_unarmed_survivors(self):
        game, alice, bob = make_game()
        warship = add_fleet(game, alice, designs.FRIGATE, 50, 50)
        scout = add_fleet(game, bob, designs.SCOUT, 50, 50)

        process_combat(game)

        assert game.get_fleet(warship.id) is not None
        assert game.get_fleet(scout.id) is None

    def test_same_owner_fleets_do_not_fight(self):
        game, alice, bob = make_game()
        f1 = add_fleet(game, alice, designs.FRIGATE, 50, 50)
        f2 = add_fleet(game, alice, designs.SCOUT, 50, 50)

        process_combat(game)

        assert game.get_fleet(f1.id) is not None
        assert game.get_fleet(f2.id) is not None

    def test_unarmed_fleets_do_not_fight(self):
        game, alice, bob = make_game()
        s1 = add_fleet(game, alice, designs.SCOUT, 50, 50)
        s2 = add_fleet(game, bob, designs.SCOUT, 50, 50)

        process_combat(game)

        # Two unarmed sides: nobody can shoot, both survive
        assert game.get_fleet(s1.id) is not None
        assert game.get_fleet(s2.id) is not None

    def test_distant_fleets_do_not_fight(self):
        game, alice, bob = make_game()
        f1 = add_fleet(game, alice, designs.FRIGATE, 50, 50)
        f2 = add_fleet(game, bob, designs.FRIGATE, 80, 80)

        process_combat(game)

        assert game.get_fleet(f1.id) is not None
        assert game.get_fleet(f2.id) is not None

    def test_combat_is_seeded_deterministic(self):
        def run():
            game, alice, bob = make_game()
            add_fleet(game, alice, designs.DESTROYER, 50, 50, count=2)
            add_fleet(game, bob, designs.DESTROYER, 50, 50, count=2)
            process_combat(game)
            return sorted(
                (f.owner_id, len(f.ships), sum(s.damage for s in f.ships))
                for f in game.fleets
            )

        assert run() == run()


class TestBombardment:
    def test_bombardment_kills_colonists(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        add_fleet(game, alice, designs.CRUISER, bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombardment(game)

        # Cruiser attack 60 * 50 = 3000 killed (no defenses)
        assert bob_home.population == pop_before - 3000

    def test_defenses_mitigate(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.defenses = 20  # divisor 1 + 0.05*20 = 2
        add_fleet(game, alice, designs.CRUISER, bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombardment(game)

        assert bob_home.population == pop_before - 1500

    def test_armed_defender_blocks_bombardment(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        add_fleet(game, alice, designs.CRUISER, bob_home.x, bob_home.y)
        add_fleet(game, bob, designs.FRIGATE, bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombardment(game)

        assert bob_home.population == pop_before

    def test_extinction_reverts_planet_and_halves_infrastructure(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.population = 1000
        bob_home.mines = 10
        bob_home.factories = 8
        add_fleet(game, alice, designs.CRUISER, bob_home.x, bob_home.y)

        process_bombardment(game)

        assert bob_home.population == 0
        assert bob_home.owner_id is None
        assert bob_home.mines == 5
        assert bob_home.factories == 4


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
        add_fleet(game, bob, designs.COLONY_SHIP, 10, 10, colonists=5000)

        check_victory(game)

        assert not bob.eliminated
        assert game.status == "active"

    def test_planet_fraction_win(self):
        game, alice, bob = make_game()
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
        """Full turn loop: Alice's cruisers wipe out Bob."""
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.population = 50_000  # small colony, quick war
        fleet = add_fleet(game, alice, designs.CRUISER, bob_home.x, bob_home.y, count=3)
        # Remove Bob's scout so elimination is clean
        for f in list(game.fleets):
            if f.owner_id == bob.id:
                game.remove_fleet(f.id)

        for _ in range(20):
            TurnProcessor(game).process_full_turn([])
            if game.status == "finished":
                break

        assert bob.eliminated
        assert game.status == "finished"
        assert game.winner_id == alice.id
        assert any(e.kind == "victory" for e in game.events)
