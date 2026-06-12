"""Player and Race models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Set, Dict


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
    # Ship designs
    ship_designs: Dict[int, str] = field(default_factory=dict)  # id -> name

    def get_scanner_range(self, base_range: float) -> float:
        """Get effective scanner range including race bonus."""
        return base_range + self.race.scanner_bonus
