"""M8 endgame & exotics: victory conditions, scoring, packets, wormholes,
random events, and the Mystery Trader."""


from stars.engine import events as galactic_events
from stars.engine import packets, racewizard, rules, scoring, shipyard, wormholes
from stars.engine.game import create_new_game
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.fleet import Fleet, Ship
from stars.models.orders import PlayerOrders, SendPacketOrder
from stars.models.packet import MineralPacket
from stars.models.trader import MysteryTrader
from stars.models.victory import VictoryConditions
from stars.models.wormhole import Wormhole


def make_game(seed=3, conditions=None):
    game = create_new_game(
        ["Alice", "Bob"], galaxy_size="small", seed=seed,
        victory_conditions=conditions,
    )
    return game, game.players[0], game.players[1]


def register(game, name, hull_id, fills, owner_id=None):
    design = shipyard.compile_design(
        name, shipyard.HULLS[hull_id], fills,
        design_id=game.allocate_design_id(), owner_id=owner_id,
    )
    game.ship_designs[design.id] = design
    return design


def add_fleet(game, player, design, x, y, count=1, **cargo):
    ships = [
        Ship(
            id=game.allocate_ship_id(),
            design_id=design.id,
            fuel=design.fuel_capacity,
            **cargo,
        )
        for _ in range(count)
    ]
    fleet = Fleet(
        id=game.allocate_fleet_id(), name=f"{player.name} {design.name}",
        owner_id=player.id, x=x, y=y, ships=ships,
    )
    game.add_fleet(fleet)
    return fleet


def give_planets(game, player, count):
    given = 0
    for planet in game.galaxy.planets:
        if given >= count:
            break
        if planet.owner_id is None:
            planet.owner_id = player.id
            planet.population = 50_000
            given += 1
    return given


class TestVictoryConditions:
    def test_default_is_the_pre_m8_planet_share(self):
        game, alice, bob = make_game()
        conditions = game.victory_conditions
        assert conditions.enabled_conditions() == ["planet_fraction"]
        assert conditions.planet_fraction == rules.VICTORY_PLANET_FRACTION

    def test_min_turns_holds_off_an_early_win(self):
        game, alice, bob = make_game()
        give_planets(game, alice, len(game.galaxy.planets))

        game.turn = game.victory_conditions.min_turns - 1
        scoring.check_victory(game)
        assert game.status == "active"

        game.turn = game.victory_conditions.min_turns
        scoring.check_victory(game)
        assert game.status == "finished"
        assert game.winner_id == alice.id

    def test_last_survivor_wins_regardless_of_min_turns(self):
        game, alice, bob = make_game()
        bob_home = game.galaxy.get_planet(bob.home_world_id)
        bob_home.owner_id = None
        bob_home.population = 0
        game.turn = 1

        scoring.check_victory(game)

        assert bob.eliminated
        assert game.status == "finished"
        assert game.winner_id == alice.id

    def test_tech_condition(self):
        conditions = VictoryConditions(
            planet_fraction_enabled=False,
            tech_enabled=True,
            tech_level=5,
            tech_fields=2,
            min_turns=0,
        )
        game, alice, bob = make_game(conditions=conditions)

        scoring.check_victory(game)
        assert game.status == "active"

        alice.tech_levels["weapons"] = 5
        alice.tech_levels["energy"] = 6
        scoring.check_victory(game)

        assert game.status == "finished"
        assert game.winner_id == alice.id

    def test_exceed_second_place_condition(self):
        conditions = VictoryConditions(
            planet_fraction_enabled=False,
            exceed_second_enabled=True,
            exceed_second_fraction=0.5,
            min_turns=0,
        )
        game, alice, bob = make_game(conditions=conditions)
        give_planets(game, alice, 6)

        snapshot = scoring.record_scores(game)
        alice_score = snapshot.by_player()[alice.id].score
        bob_score = snapshot.by_player()[bob.id].score
        assert alice_score >= bob_score * 1.5

        scoring.check_victory(game, snapshot)
        assert game.winner_id == alice.id

    def test_conditions_needed_requires_several(self):
        conditions = VictoryConditions(
            planet_fraction=0.1,
            tech_enabled=True,
            tech_level=3,
            tech_fields=1,
            conditions_needed=2,
            min_turns=0,
        )
        game, alice, bob = make_game(conditions=conditions)
        give_planets(game, alice, 6)  # planet share alone is not enough

        scoring.check_victory(game)
        assert game.status == "active"

        alice.tech_levels["weapons"] = 3
        scoring.check_victory(game)
        assert game.status == "finished"


class TestScoring:
    def test_score_rewards_territory_and_industry(self):
        game, alice, bob = make_game()
        base = scoring.score_for(game, alice).score
        give_planets(game, alice, 4)
        grown = scoring.score_for(game, alice)

        assert grown.score > base
        assert grown.planets >= 5  # homeworld + the four granted

    def test_history_is_public_and_capped(self):
        game, alice, bob = make_game()
        for _ in range(3):
            TurnProcessor(game).process_full_turn([])

        assert len(game.score_history) == 3
        latest = game.score_history[-1]
        # Every player appears in every row: the graph is public
        assert {e.player_id for e in latest.entries} == {alice.id, bob.id}

    def test_view_carries_the_score_graph(self):
        game, alice, bob = make_game()
        TurnProcessor(game).process_full_turn([])
        from stars.engine.scanner import Scanner

        scan = Scanner(game.ship_designs).calculate_visibility(
            game.galaxy, game.fleets, alice
        )
        view = Serializer().turn_result_to_dict(game, alice.id, scan)

        assert view["score_history"]
        assert {e["player_id"] for e in view["score_history"][-1]["entries"]} == {
            alice.id,
            bob.id,
        }
        assert view["victory_conditions"]["planet_fraction_enabled"]


class TestPackets:
    def _driver_planet(self, game, player):
        planet = game.galaxy.get_planet(player.home_world_id)
        planet.has_mass_driver = True
        planet.surface_ironium = 500
        return planet

    def test_launch_spends_minerals_and_flies(self):
        game, alice, bob = make_game()
        source = self._driver_planet(game, alice)
        target = game.galaxy.get_planet(bob.home_world_id)
        processor = TurnProcessor(game)

        result = processor.process_orders(
            PlayerOrders(
                player_id=alice.id,
                turn=game.turn,
                orders=[
                    SendPacketOrder(
                        planet_id=source.id,
                        target_planet_id=target.id,
                        ironium=200,
                    )
                ],
            )
        )

        assert result.order_results[0].success
        assert source.surface_ironium == 300
        assert len(game.packets) == 1
        assert game.packets[0].warp == rules.MASS_DRIVER_WARP

    def test_target_with_a_driver_catches_it_intact(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(alice.home_world_id)
        target.has_mass_driver = True
        before = target.surface_ironium
        game.packets.append(
            MineralPacket(
                id=1, owner_id=alice.id, x=target.x + 3, y=target.y,
                target_planet_id=target.id, warp=rules.MASS_DRIVER_WARP,
                ironium=300,
            )
        )

        packets.process_packets(game)

        assert target.surface_ironium == before + 300
        assert target.population > 0
        assert any(e.kind == "packet_caught" for e in game.events)

    def test_unmatched_speed_cracks_the_planet(self):
        game, alice, bob = make_game()
        target = game.galaxy.get_planet(bob.home_world_id)
        target.defenses = 20
        pop_before = target.population
        game.packets.append(
            MineralPacket(
                id=1, owner_id=alice.id, x=target.x + 3, y=target.y,
                target_planet_id=target.id, warp=8, ironium=300,
            )
        )

        packets.process_packets(game)

        assert target.population < pop_before
        assert target.defenses < 20
        # Only part of the load is dug back out
        assert 0 < target.surface_ironium <= 300
        assert any(e.kind == "packet_impact" for e in game.events)

    def test_pp_throws_faster_than_it_can_be_caught(self):
        game, alice, bob = make_game()
        alice.race.prt = "PP"
        source = self._driver_planet(game, alice)

        assert packets.driver_warp(game, source) == (
            rules.MASS_DRIVER_WARP + rules.PP_DRIVER_BONUS_WARP
        )

    def test_packet_needs_a_driver_and_a_real_load(self):
        game, alice, bob = make_game()
        source = game.galaxy.get_planet(alice.home_world_id)
        target = game.galaxy.get_planet(bob.home_world_id)
        source.surface_ironium = 500
        processor = TurnProcessor(game)

        order = SendPacketOrder(
            planet_id=source.id, target_planet_id=target.id, ironium=100
        )
        assert "mass driver" in processor.validate_send_packet_order(order, alice.id)

        source.has_mass_driver = True
        assert processor.validate_send_packet_order(order, alice.id) is None

        tiny = SendPacketOrder(
            planet_id=source.id, target_planet_id=target.id, ironium=1
        )
        assert "at least" in processor.validate_send_packet_order(tiny, alice.id)

    def test_pp_trait_is_priced(self):
        game, alice, bob = make_game()
        base, errors = racewizard.validate_race(alice.race)
        assert not errors
        alice.race.prt = "PP"
        remaining, errors = racewizard.validate_race(alice.race)
        assert not errors
        assert remaining == base - racewizard.PRT_COSTS["PP"]


class TestWormholes:
    def test_generated_pairs_are_linked_and_clear_of_planets(self):
        game, alice, bob = make_game()

        assert game.wormholes
        assert len(game.wormholes) % 2 == 0
        for hole in game.wormholes:
            partner = next(h for h in game.wormholes if h.id == hole.partner_id)
            assert partner.partner_id == hole.id
            for planet in game.galaxy.planets:
                assert (
                    planet.distance_to(hole.x, hole.y)
                    >= rules.WORMHOLE_MIN_PLANET_DISTANCE
                )

    def test_moving_fleet_is_swept_to_the_far_mouth(self):
        game, alice, bob = make_game()
        entry, exit_hole = game.wormholes[0], game.wormholes[1]
        design = register(game, "Scout", 1, [1, 16, None])
        fleet = add_fleet(game, alice, design, entry.x, entry.y)

        wormholes.process_wormhole_transits(game, [fleet.id])

        assert (fleet.x, fleet.y) == (exit_hole.x, exit_hole.y)
        assert any(e.kind == "wormhole_transit" for e in game.events)

    def test_parked_fleet_is_not_swept_again(self):
        game, alice, bob = make_game()
        entry = game.wormholes[0]
        design = register(game, "Scout", 1, [1, 16, None])
        fleet = add_fleet(game, alice, design, entry.x, entry.y)

        wormholes.process_wormhole_transits(game, [])  # nobody moved

        assert (fleet.x, fleet.y) == (entry.x, entry.y)

    def test_unstable_mouths_drift_but_avoid_planets(self):
        game, alice, bob = make_game()
        hole = game.wormholes[0]
        hole.stability = "unstable"
        before = (hole.x, hole.y)

        for _ in range(20):
            wormholes.process_wormhole_drift(game)
            for planet in game.galaxy.planets:
                assert (
                    planet.distance_to(hole.x, hole.y)
                    >= rules.WORMHOLE_MIN_PLANET_DISTANCE
                )

        assert (hole.x, hole.y) != before


class TestRandomEvents:
    def test_comet_enriches_and_kills(self):
        game, alice, bob = make_game()
        home = game.galaxy.get_planet(alice.home_world_id)
        home.ironium = home.boranium = home.germanium = 10
        pop_before = home.population
        # Force the strike onto a known planet
        game.rng.choice = lambda seq: home if seq is game.galaxy.planets else seq[0]

        galactic_events._comet_strike(game)

        assert home.ironium > 10
        assert home.population < pop_before
        assert any(e.kind == "comet" for e in game.events)

    def test_events_are_deterministic(self):
        def run():
            game, _, _ = make_game(seed=11)
            for _ in range(25):
                TurnProcessor(game).process_full_turn([])
            return Serializer().game_to_dict(game)

        assert run() == run()


class TestMysteryTrader:
    def test_trader_trades_minerals_for_tech(self):
        game, alice, bob = make_game()
        game.trader = MysteryTrader(
            x=50, y=50, destination_x=50, destination_y=90
        )
        design = register(game, "Freighter", 3, [1, 23, 23, None])
        fleet = add_fleet(
            game, alice, design, 50, 50, cargo_ironium=rules.TRADER_PRICE
        )
        alice.tech_levels["biotechnology"] = 0
        alice.tech_levels["weapons"] = 5

        galactic_events._trade_with(game, game.trader)

        # Pays with its whole hold and gets its weakest field bumped
        assert fleet.get_total_cargo()["ironium"] == 0
        assert alice.tech_levels["biotechnology"] == 1
        assert any(e.kind == "mystery_trader" for e in game.events)

    def test_trader_ignores_a_light_purse(self):
        game, alice, bob = make_game()
        game.trader = MysteryTrader(
            x=50, y=50, destination_x=50, destination_y=90
        )
        design = register(game, "Freighter", 3, [1, 23, 23, None])
        add_fleet(game, alice, design, 50, 50, cargo_ironium=5)
        before = dict(alice.tech_levels)

        assert galactic_events._trade_with(game, game.trader) is False
        assert alice.tech_levels == before

    def test_trader_moves_and_departs(self):
        game, alice, bob = make_game()
        game.trader = MysteryTrader(
            x=0, y=0, destination_x=10, destination_y=0
        )

        galactic_events.process_mystery_trader(game)

        # warp 7 covers 49 LY/turn, so it reaches the far point and leaves
        assert game.trader is None


class TestSerialization:
    def test_m8_state_roundtrips(self):
        game, alice, bob = make_game()
        game.galaxy.get_planet(alice.home_world_id).has_mass_driver = True
        game.packets.append(
            MineralPacket(
                id=game.allocate_packet_id(), owner_id=alice.id, x=10, y=10,
                target_planet_id=0, warp=6, ironium=120,
            )
        )
        # A far destination, so the trader is still abroad after the turn
        game.trader = MysteryTrader(x=1, y=2, destination_x=95, destination_y=95)
        game.victory_conditions.tech_enabled = True
        TurnProcessor(game).process_full_turn([])

        serializer = Serializer()
        data = serializer.game_to_dict(game)
        reloaded = serializer.dict_to_game(data)

        assert serializer.game_to_dict(reloaded) == data
        assert reloaded.wormholes and reloaded.packets
        assert reloaded.trader is not None
        assert reloaded.victory_conditions.tech_enabled
        assert reloaded.score_history

    def test_old_saves_get_the_default_victory_table(self):
        game, alice, bob = make_game()
        serializer = Serializer()
        data = serializer.game_to_dict(game)
        # A pre-M8 save has none of the new keys
        for key in (
            "victory_conditions", "score_history", "packets", "wormholes",
            "trader", "next_packet_id", "next_wormhole_id",
        ):
            data.pop(key, None)

        reloaded = serializer.dict_to_game(data)

        assert reloaded.victory_conditions == VictoryConditions()
        assert reloaded.packets == [] and reloaded.wormholes == []
        assert reloaded.trader is None

    def test_view_hides_distant_packets_and_wormholes(self):
        game, alice, bob = make_game()
        from stars.engine.scanner import Scanner

        far = MineralPacket(
            id=1, owner_id=bob.id, x=-500, y=-500, target_planet_id=0,
            warp=5, ironium=100,
        )
        game.packets.append(far)
        game.wormholes.append(
            Wormhole(id=99, partner_id=99, x=-500, y=-500)
        )
        scan = Scanner(game.ship_designs).calculate_visibility(
            game.galaxy, game.fleets, alice
        )

        view = Serializer().turn_result_to_dict(game, alice.id, scan)

        assert all(p["id"] != 1 for p in view["packets"])
        assert all(w["id"] != 99 for w in view["wormholes"])
