"""Galaxy and Planet models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, List


@dataclass
class Planet:
    """A planet in the galaxy."""

    id: int
    name: str
    x: float
    y: float
    # Environment stats (0-100 scale)
    gravity: int
    temperature: int
    radiation: int
    # Mineral concentrations (0-100)
    ironium: int
    boranium: int
    germanium: int
    # Ownership
    owner_id: Optional[int] = None
    # Population (in thousands)
    population: int = 0

    def distance_to(self, x: float, y: float) -> float:
        """Calculate distance to a point in light-years."""
        return ((self.x - x) ** 2 + (self.y - y) ** 2) ** 0.5

    def distance_to_planet(self, other: "Planet") -> float:
        """Calculate distance to another planet."""
        return self.distance_to(other.x, other.y)


@dataclass
class Galaxy:
    """The game galaxy containing all planets."""

    width: float
    height: float
    planets: List[Planet] = field(default_factory=list)

    def get_planet(self, planet_id: int) -> Optional[Planet]:
        """Get a planet by ID."""
        for planet in self.planets:
            if planet.id == planet_id:
                return planet
        return None

    def get_planets_in_range(
        self, x: float, y: float, range_ly: float
    ) -> List[Planet]:
        """Get all planets within range of a point."""
        return [p for p in self.planets if p.distance_to(x, y) <= range_ly]
