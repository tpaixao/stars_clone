"""Public scoring and the configurable victory check.

Score is deliberately public — every player sees every player's score each
turn (``GameState.score_history``), which is what makes the score graph and
the "exceed second place" victory condition meaningful.

The weights live in ``rules.SCORE_WEIGHTS``; the shape mirrors the
original's mix of territory, people, industry, research and fleet.
"""

from __future__ import annotations

from typing import List, Optional

from ..models.events import GameEvent
from ..models.player import Player
from ..models.victory import ScoreEntry, ScoreSnapshot
from . import rules
from .economy import planet_resources
from .game import GameState


def _capital_ships(game: GameState, player: Player) -> int:
    """Armed ships the player has in service (starbases excluded)."""
    return sum(
        1
        for fleet in game.fleets
        if fleet.owner_id == player.id
        for ship in fleet.ships
        for design in [game.ship_designs.get(ship.design_id)]
        if design is not None and design.attack > 0
    )


def score_for(game: GameState, player: Player) -> ScoreEntry:
    """Compute one player's current score and its components."""
    planets = [p for p in game.galaxy.planets if p.owner_id == player.id]
    population = sum(p.population for p in planets)
    resources = sum(planet_resources(p, player.race) for p in planets)
    tech_levels = sum(player.tech_levels.values())
    starbases = sum(1 for p in planets if p.starbase is not None)
    capital_ships = _capital_ships(game, player)

    weights = rules.SCORE_WEIGHTS
    score = int(
        len(planets) * weights["planet"]
        + population // rules.SCORE_POPULATION_DIVISOR * weights["population"]
        + resources * weights["resources"]
        + tech_levels * weights["tech_level"]
        + starbases * weights["starbase"]
        + capital_ships * weights["capital_ship"]
    )
    return ScoreEntry(
        player_id=player.id,
        score=max(0, score),
        planets=len(planets),
        population=population,
        resources=resources,
        tech_levels=tech_levels,
        starbases=starbases,
        capital_ships=capital_ships,
    )


def record_scores(game: GameState) -> ScoreSnapshot:
    """Score every player and append the row to the public history."""
    snapshot = ScoreSnapshot(
        turn=game.turn,
        entries=[score_for(game, p) for p in game.players],
    )
    game.score_history.append(snapshot)
    if len(game.score_history) > rules.SCORE_HISTORY_LIMIT:
        del game.score_history[: -rules.SCORE_HISTORY_LIMIT]
    return snapshot


def _meets(
    game: GameState,
    player: Player,
    condition: str,
    entry: ScoreEntry,
    snapshot: ScoreSnapshot,
) -> bool:
    """Whether a player currently satisfies one named victory condition."""
    conditions = game.victory_conditions
    if condition == "planet_fraction":
        total = len(game.galaxy.planets)
        return (
            total > 0 and entry.planets / total >= conditions.planet_fraction
        )
    if condition == "tech":
        reached = sum(
            1
            for level in player.tech_levels.values()
            if level >= conditions.tech_level
        )
        return reached >= conditions.tech_fields
    if condition == "score":
        return entry.score >= conditions.score
    if condition == "exceed_second":
        rivals = [
            e.score
            for e in snapshot.entries
            if e.player_id != player.id
            and not (game.get_player(e.player_id) or player).eliminated
        ]
        if not rivals:
            return True
        best_rival = max(rivals)
        if best_rival <= 0:
            return entry.score > 0
        return entry.score >= best_rival * (1 + conditions.exceed_second_fraction)
    if condition == "capital_ships":
        return entry.capital_ships >= conditions.capital_ships
    return False


def conditions_met(
    game: GameState, player: Player, snapshot: ScoreSnapshot
) -> List[str]:
    """The enabled victory conditions this player currently holds."""
    entry = snapshot.by_player().get(player.id) or score_for(game, player)
    return [
        name
        for name in game.victory_conditions.enabled_conditions()
        if _meets(game, player, name, entry, snapshot)
    ]


def check_victory(game: GameState, snapshot: Optional[ScoreSnapshot] = None) -> None:
    """Update eliminations and finish the game when someone has won.

    A player is eliminated once they hold no planet and have no colonists
    in transit. The last survivor always wins; otherwise a player wins by
    holding at least ``conditions_needed`` of the enabled conditions, no
    earlier than ``min_turns``.
    """
    if game.status == "finished":
        return

    for player in game.players:
        if player.eliminated:
            continue
        owns_planet = any(p.owner_id == player.id for p in game.galaxy.planets)
        if owns_planet:
            continue
        has_loaded_colonizer = any(
            game.ship_designs.get(s.design_id)
            and game.ship_designs[s.design_id].is_colonizer
            and s.cargo_colonists > 0
            for f in game.fleets
            if f.owner_id == player.id
            for s in f.ships
        )
        if not has_loaded_colonizer:
            player.eliminated = True
            game.events.append(
                GameEvent(
                    turn=game.turn,
                    kind="elimination",
                    text=f"{player.name} has been eliminated.",
                    player_id=None,
                )
            )

    survivors = [p for p in game.players if not p.eliminated]
    winner = None
    reason = ""
    if len(survivors) == 1:
        winner = survivors[0]
        reason = "is the last empire standing"
    elif game.turn >= game.victory_conditions.min_turns:
        if snapshot is None:
            snapshot = ScoreSnapshot(
                turn=game.turn,
                entries=[score_for(game, p) for p in game.players],
            )
        needed = max(1, game.victory_conditions.conditions_needed)
        for player in survivors:
            met = conditions_met(game, player, snapshot)
            if len(met) >= needed:
                winner = player
                reason = "met " + ", ".join(met)
                break

    if winner is not None:
        game.status = "finished"
        game.winner_id = winner.id
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="victory",
                text=f"{winner.name} has won the game — {reason}!",
                player_id=None,
            )
        )
