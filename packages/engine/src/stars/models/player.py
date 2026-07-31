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


def default_tech_levels() -> Dict[str, int]:
    return {f: 0 for f in RESEARCH_FIELDS}


def default_research_progress() -> Dict[str, int]:
    return {f: 0 for f in RESEARCH_FIELDS}


@dataclass
class Race:
    """A player's race with traits."""

    name: str
    # Simplified traits for MVP
    scanner_bonus: float = 0.0  # Additional scanner range in LY
    # Habitability ranges (ideal values, 0-100)
    ideal_gravity: int = 50
    ideal_temperature: int = 50
    ideal_radiation: int = 50
    # Maximum fractional population growth per turn (at 100% habitability)
    growth_rate: float = 0.10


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

    def get_scanner_range(self, base_range: float) -> float:
        """Get effective scanner range including race bonus."""
        return base_range + self.race.scanner_bonus
