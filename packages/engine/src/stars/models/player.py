"""Player and Race models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Set, Dict


RESEARCH_FIELDS = (
    "energy",
    "weapons",
    "propulsion",
    "construction",
    "electronics",
    "biotechnology",
)

# Diplomatic stances toward another player. The default (no entry) is
# "enemy", which reproduces the pre-relations everyone-hostile behavior.
RELATION_STANCES = ("friend", "neutral", "enemy")
DEFAULT_RELATION = "enemy"


def default_tech_levels() -> Dict[str, int]:
    return {f: 0 for f in RESEARCH_FIELDS}


def default_research_progress() -> Dict[str, int]:
    return {f: 0 for f in RESEARCH_FIELDS}


@dataclass
class Race:
    """A player's race: habitability envelope, economy, research, traits.

    Every default reproduces the pre-race-wizard behavior, so old saves and
    default-generated players play exactly as before. Numeric defaults
    mirror the matching constants in ``engine/rules.py`` (the models layer
    cannot import it); the race wizard prices deviations from them.
    """

    name: str
    scanner_bonus: float = 0.0  # Additional scanner range in LY

    # Habitability envelope per environment axis: the planet value falls
    # from 1.0 at ideal to 0.0 at the band edge; outside the band the world
    # is hostile (negative habitability). An axis in ``immunities`` is
    # always perfectly comfortable.
    ideal_gravity: int = 50
    gravity_low: int = 0
    gravity_high: int = 100
    ideal_temperature: int = 50
    temperature_low: int = 0
    temperature_high: int = 100
    ideal_radiation: int = 50
    radiation_low: int = 0
    radiation_high: int = 100
    immunities: Set[str] = field(default_factory=set)  # axis names

    # Maximum fractional population growth per turn (at 100% habitability)
    growth_rate: float = 0.10

    # Economy: how efficiently colonists produce and operate infrastructure
    colonists_per_resource: int = 1000
    colonists_per_factory: int = 2500  # colonists to operate one factory
    factory_output: int = 1  # resources per operated factory
    colonists_per_mine: int = 1000  # colonists to operate one mine
    mine_output: float = 1.0  # multiplies each mine's extraction rate

    # Per-field research cost multiplier (missing field = 1.0)
    research_cost_multipliers: Dict[str, float] = field(default_factory=dict)

    # Primary/lesser racial traits. Storage is ahead of behavior: only the
    # traits listed in engine/racewizard.py are selectable, and each trait's
    # effects land with its host feature.
    prt: str = "JOAT"
    lrts: Set[str] = field(default_factory=set)

    def hab_band(self, axis: str):
        """(low, ideal, high) for an environment axis name."""
        return (
            getattr(self, f"{axis}_low"),
            getattr(self, f"ideal_{axis}"),
            getattr(self, f"{axis}_high"),
        )


@dataclass
class Player:
    """A player in the game."""

    id: int
    name: str
    race: Race
    home_world_id: Optional[int] = None
    # Known object IDs (fog of war)
    known_planets: Set[int] = field(default_factory=set)
    known_fleets: Set[int] = field(default_factory=set)
    # Enemy design ids whose full stats were revealed by meeting them in battle
    known_enemy_designs: Set[int] = field(default_factory=set)
    # Research
    tech_levels: Dict[str, int] = field(default_factory=default_tech_levels)
    research_field: str = "construction"
    research_budget_pct: int = 15
    research_progress: Dict[str, int] = field(default_factory=default_research_progress)
    # Elimination
    eliminated: bool = False
    # Diplomatic stance toward other players (player id -> stance). A
    # missing entry means DEFAULT_RELATION ("enemy"), so old saves and
    # default players keep the everyone-hostile behavior.
    relations: Dict[int, str] = field(default_factory=dict)

    def relation_to(self, other_id: int) -> str:
        """This player's stance toward another player."""
        if other_id == self.id:
            return "friend"
        return self.relations.get(other_id, DEFAULT_RELATION)

    def get_scanner_range(self, base_range: float) -> float:
        """Get effective scanner range including race bonus."""
        return base_range + self.race.scanner_bonus
