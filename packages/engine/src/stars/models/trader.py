"""Mystery Trader model.

A lone ship crossing the galaxy on its own errand. Meet it with a hold
full of minerals and it hands over knowledge; ignore it and it leaves.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MysteryTrader:
    """The wandering trader's position and where it is headed."""

    x: float
    y: float
    destination_x: float
    destination_y: float

    def distance_to(self, x: float, y: float) -> float:
        """Distance from the trader to a point."""
        return ((self.x - x) ** 2 + (self.y - y) ** 2) ** 0.5
