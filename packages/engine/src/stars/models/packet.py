"""Mineral packet model.

A mass driver hurls a lump of minerals at another planet. The packet
crosses the galaxy over several turns at the warp it was thrown at; on
arrival the target either **catches** it (its own driver is rated at least
as fast, so the minerals land intact) or is **struck** by it — colonists
die, defenses shatter, and only part of the cargo survives the crater.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MineralPacket:
    """Minerals in flight between two planets."""

    id: int
    owner_id: int
    x: float
    y: float
    target_planet_id: int
    warp: int
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0

    def total_mass(self) -> int:
        """kT of minerals aboard."""
        return self.ironium + self.boranium + self.germanium

    def distance_to(self, x: float, y: float) -> float:
        """Distance from the packet to a point."""
        return ((self.x - x) ** 2 + (self.y - y) ** 2) ** 0.5
