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

    def test_selfplay_is_deterministic(self):
        from stars.io.serializer import Serializer

        s = Serializer()
        a = s.game_to_dict(play(num_players=2, seed=7, max_turns=30, verbose=False))
        b = s.game_to_dict(play(num_players=2, seed=7, max_turns=30, verbose=False))
        import json

        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
