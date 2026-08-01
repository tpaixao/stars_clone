"""M5 combat fidelity: initiative, range classes, battle plans, relations,
and the structured battle log."""

from stars.engine import minefields, rules, shipyard
from stars.engine.combat import hostile, process_bombardment, process_combat
from stars.engine.game import create_new_game
from stars.engine.scanner import Scanner
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.battle import BattlePlan
from stars.models.fleet import Fleet, Ship
from stars.models.minefield import Minefield
from stars.models.orders import (
    GateJumpOrder,
    PlayerOrders,
    SetBattlePlanOrder,
    SetRelationOrder,
)


def make_game(num_players=2):
    names = ["Alice", "Bob", "Carol"][:num_players]
    game = create_new_game(names, galaxy_size="small", seed=3)
    return (game, *game.players)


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


def add_fleet(game, player, design, x, y, count=1, plan=None):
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
        name=f"{player.name} {design.name}s",
        owner_id=player.id,
        x=x,
        y=y,
        ships=ships,
        battle_plan=plan or BattlePlan(),
    )
    game.add_fleet(fleet)
    return fleet


# Recipes (component ids: 1 engine, 5 Laser, 6 X-Ray, 8 Delta Torpedo,
# 9 Heavy Blaster, 10 Tritanium Armor)

def beam_frigate(game):
    return register(game, "Beam Frigate", 4, [1, 6, 6, 10, None])


def armed_scout(game):
    # Scout hull: engine/electronics/general — laser in the general slot
    return register(game, "Armed Scout", 1, [1, None, 5])


def token_record(battle, design):
    return next(t for t in battle.tokens if t.design_id == design.id)


class TestInitiativeAndRanges:
    def test_catalog_compiles_initiative_and_batteries(self):
        game, alice, bob = make_game()
        frigate = beam_frigate(game)
        assert frigate.initiative == shipyard.HULLS[4].initiative == 4
        assert [(b.kind, b.range) for b in frigate.batteries()] == [("beam", 1)]

        blaster = register(game, "Blaster", 5, [1, 9, 8, 8, None, None, 18])
        # Battle Computer grants +1 initiative on top of the Destroyer's 3
        assert blaster.initiative == 4
        assert [(b.kind, b.range, b.attack) for b in blaster.batteries()] == [
            ("beam", 2, 50),
            ("torpedo", 3, 50),
        ]

    def test_higher_initiative_fires_first(self):
        """A Frigate (initiative 4) one-shots an armed Scout (initiative 1)
        before the scout ever fires."""
        game, alice, bob = make_game()
        attacker = add_fleet(game, alice, beam_frigate(game), 50, 50)
        add_fleet(game, bob, armed_scout(game), 50, 50)

        process_combat(game)

        battle = game.battles[0]
        # The scout (armor 10, X-Ray 20/volley) dies to the first beam volley
        # and never appears as a firer in the log.
        firers = {
            a.token_id for r in battle.rounds for a in r.actions if a.kind == "fire"
        }
        scout_token = next(t for t in battle.tokens if t.design_name == "Armed Scout")
        assert scout_token.token_id not in firers
        assert all(s.damage == 0 for s in attacker.ships)

    def test_beams_hold_fire_until_range_closes(self):
        """Range-1 beams stay silent while the battle range is above 1."""
        game, alice, bob = make_game()
        add_fleet(game, alice, beam_frigate(game), 50, 50)
        add_fleet(game, bob, beam_frigate(game), 50, 50)

        process_combat(game)

        battle = game.battles[0]
        for round_record in battle.rounds:
            fires = [a for a in round_record.actions if a.kind == "fire"]
            if round_record.range > 1:
                assert fires == []
            else:
                assert fires  # both frigates open up once beams bear

    def test_heavy_blaster_outranges_lasers(self):
        """A range-2 Heavy Blaster fires a round before range-1 beams."""
        game, alice, bob = make_game()
        blaster = register(game, "Blaster DD", 5, [1, 9, None, None, 10, 10, None])
        add_fleet(game, alice, blaster, 50, 50)
        add_fleet(game, bob, beam_frigate(game), 50, 50)

        process_combat(game)

        battle = game.battles[0]
        round2 = next(r for r in battle.rounds if r.range == 2)
        blaster_token = token_record(battle, blaster)
        assert [a.token_id for a in round2.actions if a.kind == "fire"] == [
            blaster_token.token_id
        ]


class TestBattlePlans:
    def test_disengage_escapes_the_battle(self):
        game, alice, bob = make_game()
        add_fleet(game, alice, beam_frigate(game), 50, 50)
        runner = add_fleet(
            game,
            bob,
            game.ship_designs[1],  # unarmed starter scout
            50,
            50,
            plan=BattlePlan(tactic="disengage"),
        )

        process_combat(game)

        # The scout flees at the end of round DISENGAGE_ROUNDS, before the
        # frigate's range-1 beams ever bear, and survives.
        assert game.get_fleet(runner.id) is not None
        battle = game.battles[0]
        scout_token = next(t for t in battle.tokens if t.fleet_id == runner.id)
        assert scout_token.fled
        assert any(
            a.kind == "flee" and a.token_id == scout_token.token_id
            for r in battle.rounds
            for a in r.actions
        )
        assert len(battle.rounds) == rules.DISENGAGE_ROUNDS

    def test_armed_targets_before_unarmed(self):
        game, alice, bob = make_game()
        torp = register(game, "Torp DD", 5, [1, 8, 8, 8, None, None, None])
        add_fleet(game, alice, torp, 50, 50)
        armed = add_fleet(game, bob, beam_frigate(game), 50, 50)
        add_fleet(game, bob, game.ship_designs[1], 50, 50)  # unarmed scout

        process_combat(game)

        battle = game.battles[0]
        first_fire = next(
            a for r in battle.rounds for a in r.actions if a.kind == "fire"
        )
        armed_token = next(t for t in battle.tokens if t.fleet_id == armed.id)
        assert first_fire.target_id == armed_token.token_id

    def test_battle_plan_order_sets_plan(self):
        game, alice, bob = make_game()
        fleet = add_fleet(game, alice, beam_frigate(game), 50, 50)
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[
                    SetBattlePlanOrder(
                        fleet_id=fleet.id, tactic="disengage", primary_target="starbase"
                    )
                ],
            )
        )

        assert result.order_results[0].success
        assert fleet.battle_plan.tactic == "disengage"
        assert fleet.battle_plan.primary_target == "starbase"

    def test_battle_plan_order_rejects_garbage(self):
        game, alice, bob = make_game()
        fleet = add_fleet(game, alice, beam_frigate(game), 50, 50)
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[SetBattlePlanOrder(fleet_id=fleet.id, tactic="panic")],
            )
        )

        assert not result.order_results[0].success


class TestRelations:
    def test_mutual_friends_do_not_fight(self):
        game, alice, bob = make_game()
        alice.relations[bob.id] = "friend"
        bob.relations[alice.id] = "friend"
        f1 = add_fleet(game, alice, beam_frigate(game), 50, 50)
        f2 = add_fleet(game, bob, beam_frigate(game), 50, 50)

        process_combat(game)

        assert game.get_fleet(f1.id) is not None
        assert game.get_fleet(f2.id) is not None
        assert game.battles == []

    def test_one_sided_enmity_still_fights(self):
        game, alice, bob = make_game()
        alice.relations[bob.id] = "friend"  # Bob's default stance is enemy
        add_fleet(game, alice, beam_frigate(game), 50, 50)
        add_fleet(game, bob, beam_frigate(game), 50, 50)

        assert hostile(game, alice.id, bob.id)
        process_combat(game)
        assert len(game.battles) == 1

    def test_neutrals_do_not_fight(self):
        game, alice, bob = make_game()
        alice.relations[bob.id] = "neutral"
        bob.relations[alice.id] = "neutral"
        add_fleet(game, alice, beam_frigate(game), 50, 50)
        add_fleet(game, bob, beam_frigate(game), 50, 50)

        assert not hostile(game, alice.id, bob.id)
        process_combat(game)
        assert game.battles == []

    def test_relation_order(self):
        game, alice, bob = make_game()
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[
                    SetRelationOrder(player_id=bob.id, stance="friend"),
                    SetRelationOrder(player_id=alice.id, stance="friend"),
                ],
            )
        )

        assert result.order_results[0].success
        assert alice.relations[bob.id] == "friend"
        assert not result.order_results[1].success  # no self-relations

    def test_bombardment_spares_non_enemies(self):
        game, alice, bob = make_game()
        alice.relations[bob.id] = "neutral"
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.starbase = None
        cruiser = register(
            game, "Cruiser", 6, [1, 1, 9, 9, 9, 9, 10, 10, 10, None, None]
        )
        add_fleet(game, alice, cruiser, bob_home.x, bob_home.y)
        pop_before = bob_home.population

        process_bombardment(game)

        assert bob_home.population == pop_before

    def test_friendly_minefield_is_safe(self):
        game, alice, bob = make_game()
        bob.relations[alice.id] = "friend"
        game.add_minefield(
            Minefield(id=1, owner_id=bob.id, x=50, y=50, num_mines=2500)
        )
        fleet = add_fleet(game, alice, beam_frigate(game), 10, 50)
        segments = [(fleet, 10.0, 50.0, 90.0, 50.0, 9)]

        minefields.process_mine_strikes(game, segments)

        assert all(s.damage == 0 for s in fleet.ships)
        assert fleet.waypoints == []  # untouched (it had none)

    def test_friendly_stargate_is_usable(self):
        game, alice, bob = make_game()
        source = game.galaxy.get_planet(alice.home_world_id)
        target = game.galaxy.get_planet(bob.home_world_id)
        source.has_stargate = True
        target.has_stargate = True
        # Force the two homeworlds within stargate range for the test
        target.x, target.y = source.x + 50, source.y
        fleet = add_fleet(game, alice, beam_frigate(game), source.x, source.y)
        order = GateJumpOrder(fleet_id=fleet.id, target_planet_id=target.id)
        processor = TurnProcessor(game)

        # Enemy gate (default relations): rejected
        assert processor.validate_gate_jump_order(order, alice.id) is not None

        bob.relations[alice.id] = "friend"
        assert processor.validate_gate_jump_order(order, alice.id) is None


class TestBattleLog:
    def test_log_records_tokens_and_actions(self):
        game, alice, bob = make_game()
        torp = register(game, "Torp DD", 5, [1, 8, 8, 8, None, None, None])
        add_fleet(game, alice, torp, 50, 50, count=2)
        add_fleet(game, bob, beam_frigate(game), 50, 50)

        process_combat(game)

        battle = game.battles[0]
        assert {t.owner_id for t in battle.tokens} == {alice.id, bob.id}
        torp_token = token_record(battle, torp)
        assert torp_token.count_start == 2
        fires = [a for r in battle.rounds for a in r.actions if a.kind == "fire"]
        assert fires
        assert all(a.weapon in ("beam", "torpedo") for a in fires)
        # Torpedo fire carries its resolved accuracy in the log
        torpedo_fires = [a for a in fires if a.weapon == "torpedo"]
        assert torpedo_fires and all(a.accuracy > 0 for a in torpedo_fires)
        # Losses in the log match reality: the frigate token was wiped out
        frigate_token = next(t for t in battle.tokens if t.owner_id == bob.id)
        assert frigate_token.count_end == 0

    def test_battles_survive_a_save_roundtrip(self):
        game, alice, bob = make_game()
        add_fleet(game, alice, beam_frigate(game), 50, 50)
        add_fleet(game, bob, beam_frigate(game), 50, 50)
        process_combat(game)

        serializer = Serializer()
        data = serializer.game_to_dict(game)
        reloaded = serializer.dict_to_game(data)

        assert serializer.game_to_dict(reloaded) == data
        assert len(reloaded.battles) == 1

    def test_view_battles_filtered_to_participants(self):
        game, alice, bob, carol = make_game(num_players=3)
        add_fleet(game, alice, beam_frigate(game), 50, 50)
        add_fleet(game, bob, beam_frigate(game), 50, 50)
        process_combat(game)

        serializer = Serializer()
        scanner = Scanner(game.ship_designs)
        for player, expected in ((alice, 1), (bob, 1), (carol, 0)):
            scan = scanner.calculate_visibility(game.galaxy, game.fleets, player)
            view = serializer.turn_result_to_dict(game, player.id, scan)
            assert len(view["battles"]) == expected

    def test_view_carries_roster_and_relations(self):
        game, alice, bob = make_game()
        alice.relations[bob.id] = "neutral"
        serializer = Serializer()
        scan = Scanner(game.ship_designs).calculate_visibility(
            game.galaxy, game.fleets, alice
        )

        view = serializer.turn_result_to_dict(game, alice.id, scan)

        assert {p["id"] for p in view["players"]} == {alice.id, bob.id}
        assert view["relations"] == {str(bob.id): "neutral"}
        # Own fleets expose their battle plan; scanned enemies would not
        assert view["my_fleets"][0]["battle_plan"] == {
            "tactic": "attack",
            "primary_target": "armed",
        }
