"""Wormhole model.

Wormholes come in linked pairs. A fleet that ends its movement on one
mouth is flung out of the other, free of charge — a shortcut across the
map that nobody owns and everybody can use, if they can find it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Wormhole:
    """One mouth of a wormhole pair."""

    id: int
    partner_id: int
    x: float
    y: float
    # Mouths wander: how far this one drifts per turn (engine/wormholes.py)
    stability: str = "stable"  # "stable" | "unstable"

    def distance_to(self, x: float, y: float) -> float:
        """Distance from this mouth to a point."""
        return ((self.x - x) ** 2 + (self.y - y) ** 2) ** 0.5
