"""Scanner and visibility calculations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Set, Dict, Tuple

from ..models.galaxy import Galaxy, Planet
from ..models.fleet import Fleet, ShipDesign
from ..models.player import Player


@dataclass
class ScanResult:
    """Result of scanning for a player."""

    # Fully visible (owned or in scanner range)
    visible_planets: List[Planet]
    visible_fleets: List[Fleet]
    # Planet IDs that are known but not currently visible
    known_planet_ids: Set[int]


class Scanner:
    """Handles visibility and scanning calculations."""

    def __init__(self, ship_designs: Dict[int, ShipDesign]):
        self.ship_designs = ship_designs

    def get_planet_scanner_range(self, planet: Planet, player: Player) -> float:
        """Get scanner range from an owned planet.

        Planets with population have built-in scanners.
        """
        if planet.owner_id != player.id:
            return 0.0
        # Base scanner range scales with population
        base_range = min(50.0, planet.population / 1000)
        return player.get_scanner_range(base_range)

    def get_fleet_scanner_range(self, fleet: Fleet, player: Player) -> float:
        """Get scanner range from a fleet."""
        if fleet.owner_id != player.id:
            return 0.0
        base_range = fleet.get_scanner_range(self.ship_designs)
        return player.get_scanner_range(base_range)

    def calculate_visibility(
        self,
        galaxy: Galaxy,
        fleets: List[Fleet],
        player: Player,
    ) -> ScanResult:
        """Calculate what a player can see.

        Visibility comes from:
        1. Owned planets (always visible)
        2. Owned fleets (always visible)
        3. Other objects within scanner range of owned planets/fleets
        """
        visible_planets: List[Planet] = []
        visible_fleets: List[Fleet] = []
        known_planet_ids = set(player.known_planets)

        # Collect all scanner sources
        scanner_sources: List[Tuple[float, float, float]] = []  # (x, y, range)

        # Add owned planets as scanner sources
        for planet in galaxy.planets:
            if planet.owner_id == player.id:
                visible_planets.append(planet)
                known_planet_ids.add(planet.id)
                range_ly = self.get_planet_scanner_range(planet, player)
                if range_ly > 0:
                    scanner_sources.append((planet.x, planet.y, range_ly))

        # Add owned fleets as scanner sources
        for fleet in fleets:
            if fleet.owner_id == player.id:
                visible_fleets.append(fleet)
                range_ly = self.get_fleet_scanner_range(fleet, player)
                if range_ly > 0:
                    scanner_sources.append((fleet.x, fleet.y, range_ly))

        # Scan for other planets
        for planet in galaxy.planets:
            if planet.owner_id == player.id:
                continue  # Already added
            for sx, sy, srange in scanner_sources:
                if planet.distance_to(sx, sy) <= srange:
                    visible_planets.append(planet)
                    known_planet_ids.add(planet.id)
                    break

        # Scan for other fleets
        for fleet in fleets:
            if fleet.owner_id == player.id:
                continue  # Already added
            for sx, sy, srange in scanner_sources:
                if fleet.distance_to(sx, sy) <= srange:
                    visible_fleets.append(fleet)
                    break

        return ScanResult(
            visible_planets=visible_planets,
            visible_fleets=visible_fleets,
            known_planet_ids=known_planet_ids,
        )

    def update_player_knowledge(
        self, player: Player, scan_result: ScanResult
    ) -> None:
        """Update player's known objects based on scan results."""
        player.known_planets = scan_result.known_planet_ids
        # Fleets are only tracked while visible, not persistent
