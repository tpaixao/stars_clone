"""Fleet and Ship models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, List, Dict, TYPE_CHECKING


@dataclass
class ShipDesign:
    """A ship design template."""

    id: int
    name: str
    # Simplified stats for MVP
    fuel_capacity: int = 100
    scanner_range: float = 50.0  # Light-years
    warp_efficiency: float = 1.0  # Fuel per LY at warp 1


@dataclass
class Ship:
    """An individual ship in a fleet."""

    id: int
    design_id: int
    fuel: int = 100
    # Cargo (simplified for MVP)
    cargo_ironium: int = 0
    cargo_boranium: int = 0
    cargo_germanium: int = 0
    cargo_colonists: int = 0  # In thousands


@dataclass
class Fleet:
    """A fleet of ships."""

    id: int
    name: str
    owner_id: int
    x: float
    y: float
    ships: List[Ship] = field(default_factory=list)
    # Movement
    destination_x: Optional[float] = None
    destination_y: Optional[float] = None
    warp_speed: int = 0  # 0 = not moving

    def distance_to(self, x: float, y: float) -> float:
        """Calculate distance to a point."""
        return ((self.x - x) ** 2 + (self.y - y) ** 2) ** 0.5

    def is_moving(self) -> bool:
        """Check if fleet has a destination."""
        return self.destination_x is not None and self.destination_y is not None

    def get_fuel_cost(self, distance: float, warp: int) -> int:
        """Calculate fuel cost for traveling a distance at given warp.

        Simplified formula: fuel = distance * warp^2 / 10
        Higher warp speeds are less fuel efficient.
        """
        if warp <= 0:
            return 0
        return int(distance * (warp ** 2) / 10)

    def get_total_fuel(self) -> int:
        """Get total fuel across all ships."""
        return sum(ship.fuel for ship in self.ships)

    def get_scanner_range(self, designs: Dict[int, ShipDesign]) -> float:
        """Get the best scanner range in the fleet."""
        if not self.ships:
            return 0.0
        return max(
            designs.get(ship.design_id, ShipDesign(0, "default")).scanner_range
            for ship in self.ships
        )

    def consume_fuel(self, amount: int) -> None:
        """Consume fuel from ships in the fleet."""
        remaining = amount
        for ship in self.ships:
            if remaining <= 0:
                break
            consumed = min(ship.fuel, remaining)
            ship.fuel -= consumed
            remaining -= consumed
