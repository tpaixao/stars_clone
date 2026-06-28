"""Minefield model.

A minefield is a circular cloud of space mines centered at a point. The
number of mines sets its radius (computed in the engine, which owns the
balance constants — the dep-free models never import them). Fleets that
travel through an enemy field above a safe warp risk hull damage.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Minefield:
    """A circular minefield owned by one player."""

    id: int
    owner_id: int
    x: float
    y: float
    num_mines: int

    def distance_to(self, x: float, y: float) -> float:
        """Distance from the field center to a point."""
        return ((self.x - x) ** 2 + (self.y - y) ** 2) ** 0.5
