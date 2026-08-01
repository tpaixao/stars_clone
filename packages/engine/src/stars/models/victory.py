"""Configurable victory conditions and the public score model.

A game declares which conditions count and how many of them a player must
hold to win (``conditions_needed``), plus a ``min_turns`` grace period so
nobody wins on turn 3 of a tiny galaxy. Every enabled condition a player
meets counts once; the first player (in id order) to meet enough of them
after the grace period wins. Being the last survivor always wins,
regardless of the table.

Defaults reproduce the pre-M8 rule exactly — own 60% of the planets — so
old saves and existing tests are unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class VictoryConditions:
    """Which win conditions are live in a game, and how many are needed."""

    # Own this fraction of all planets in the galaxy
    planet_fraction: float = 0.60
    planet_fraction_enabled: bool = True

    # Reach ``tech_level`` in at least ``tech_fields`` research fields
    tech_level: int = 22
    tech_fields: int = 4
    tech_enabled: bool = False

    # Hold at least this score
    score: int = 11_000
    score_enabled: bool = False

    # Exceed the second-place score by this fraction (0.20 = 20% ahead)
    exceed_second_fraction: float = 0.20
    exceed_second_enabled: bool = False

    # Own at least this many armed ships
    capital_ships: int = 100
    capital_ships_enabled: bool = False

    # How many of the enabled conditions a player must hold at once, and
    # the earliest turn any of it counts.
    conditions_needed: int = 1
    min_turns: int = 30

    def enabled_conditions(self) -> List[str]:
        """Names of the conditions currently in play, in a stable order."""
        names = []
        if self.planet_fraction_enabled:
            names.append("planet_fraction")
        if self.tech_enabled:
            names.append("tech")
        if self.score_enabled:
            names.append("score")
        if self.exceed_second_enabled:
            names.append("exceed_second")
        if self.capital_ships_enabled:
            names.append("capital_ships")
        return names


@dataclass
class ScoreEntry:
    """One player's score at one turn, and the parts that made it."""

    player_id: int
    score: int = 0
    planets: int = 0
    population: int = 0
    resources: int = 0
    tech_levels: int = 0
    starbases: int = 0
    capital_ships: int = 0


@dataclass
class ScoreSnapshot:
    """Every player's score at one turn (the public score graph's rows)."""

    turn: int
    entries: List[ScoreEntry] = field(default_factory=list)

    def by_player(self) -> Dict[int, ScoreEntry]:
        return {e.player_id: e for e in self.entries}
