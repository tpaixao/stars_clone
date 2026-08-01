"""Galaxy and Planet models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, List

from .fleet import Ship
from .production import ProductionItem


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
    # Population (absolute number of colonists)
    population: int = 0
    # Infrastructure
    mines: int = 0
    factories: int = 0
    defenses: int = 0
    has_stargate: bool = False
    # Surface mineral stockpiles (kT)
    surface_ironium: int = 0
    surface_boranium: int = 0
    surface_germanium: int = 0
    # Cumulative mining counters for concentration depletion
    mined_ironium_total: int = 0
    mined_boranium_total: int = 0
    mined_germanium_total: int = 0
    # Orbital starbase (a single Ship of a starbase-hull design), or None.
    # Built/upgraded via the "starbase" production item; fights in orbital
    # battles and must fall before the planet can be bombarded.
    starbase: Optional[Ship] = None
    # Production
    production_queue: List[ProductionItem] = field(default_factory=list)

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
