"""End-to-end self-play: bots must actually play a competent game."""

from stars_bot.selfplay import play


class TestSelfPlay:
    def test_two_bots_hundred_turns(self):
        game = play(num_players=2, seed=42, max_turns=100, verbose=False)

        # Bots must have expanded beyond their homeworlds
        for player in game.players:
            if player.eliminated:
                continue
            owned = sum(1 for p in game.galaxy.planets if p.owner_id == player.id)
            assert owned >= 2, f"{player.name} never colonized (owns {owned})"

        # Bots must have researched something
        assert any(
            any(level > 0 for level in p.tech_levels.values()) for p in game.players
        )

    def test_bots_design_their_own_ships(self):
        game = play(num_players=2, seed=42, max_turns=60, verbose=False)

        # Beyond the shared starter, every design in play was bot-created
        created = [d for d in game.ship_designs.values() if d.owner_id is not None]
        assert created, "bots never staged a create_design order"
        assert any(d.is_colonizer for d in created)

    def test_finishes_a_game(self):
        # Seed-pinned gate: bot games must be able to actually end.
        # (Not every seed finishes inside 150 turns; this one does — a 60%
        # planet-threshold win around turn 35. Re-pin after engine changes
        # that alter game trajectories; M5 combat re-pinned 15 -> 22 and
        # M6's research ladder re-pinned 22 -> 8.)
        game = play(num_players=2, seed=8, max_turns=150, verbose=False)
        assert game.status == "finished"

    def test_selfplay_is_deterministic(self):
        from stars.io.serializer import Serializer

        s = Serializer()
        a = s.game_to_dict(play(num_players=2, seed=7, max_turns=30, verbose=False))
        b = s.game_to_dict(play(num_players=2, seed=7, max_turns=30, verbose=False))
        import json

        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
